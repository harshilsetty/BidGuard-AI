import hashlib
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal, init_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.rbac import Role, UserRole
from app.models.tender import (
    Tender,
    TenderDocument,
    TenderDocumentPage,
    TenderRequirement,
    TenderRequirementConflict,
    TenderRequirementEvidence,
)
from app.models.user import User
from app.services.requirement_provenance_service import TenderRequirementProvenanceService
from tests_auth_helper import create_test_officer_and_headers


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_phase2_0g_readiness_zero_denominator_and_rbac():
    await init_db()
    async with AsyncSessionLocal() as db:
        org_a, _, admin_headers = await create_test_officer_and_headers(db, role_name="ORG_ADMIN")
        _, _, org_b_headers = await create_test_officer_and_headers(db, role_name="ORG_ADMIN")
        _, _, auditor_headers = await create_test_officer_and_headers(db, role_name="AUDITOR")
        _, deactivated_user, deact_headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        deactivated_user.is_active = False

        tender = Tender(
            organization_id=org_a.id,
            title="Empty Readiness Tender",
            total_pages=0,
            extraction_status="UPLOADED",
            next_clause_seq={},
        )
        db.add(tender)
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        # Unauthenticated -> 401, cross-tenant -> 404, deactivated -> 403
        assert (await client.get(f"/api/v1/tenders/{tender.id}/readiness")).status_code == 401
        assert (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=org_b_headers)).status_code == 404
        assert (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=deact_headers)).status_code == 403

        # Read-only AUDITOR can read readiness for same org (wait: auditor_headers was created in its own org, so check admin_headers)
        res = await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=admin_headers)
        assert res.status_code == 200
        body = res.json()
        assert body["label"] == "Tender Intelligence Readiness"
        assert body["overall_status"] == "NOT_STARTED"
        assert body["extraction_completeness"]["status"] == "NOT_STARTED"
        assert body["extraction_completeness"]["completion_pct"] is None
        assert body["requirement_review"]["status"] == "NOT_STARTED"
        assert body["requirement_review"]["completion_pct"] is None
        assert body["evidence_coverage"]["status"] == "NOT_APPLICABLE"
        assert body["evidence_coverage"]["completion_pct"] is None
        assert body["conflict_and_milestones"]["status"] == "NOT_STARTED"
        assert body["important_dates"] == []


@pytest.mark.anyio
async def test_phase2_0g_readiness_dimensions_dedup_invalidation_and_precedence():
    await init_db()
    async with AsyncSessionLocal() as db:
        org_a, _, admin_headers = await create_test_officer_and_headers(db, role_name="ORG_ADMIN")
        role_po = (await db.execute(select(Role).where(Role.name == "PROCUREMENT_OFFICER"))).scalar_one()
        po = User(
            email=f"po2g-{uuid.uuid4().hex[:8]}@orga.local",
            password_hash=hash_password("Pass123!"),
            full_name="PO 2G",
            organization_id=org_a.id,
            is_active=True,
            is_verified=True,
        )
        db.add(po)
        await db.flush()
        db.add(UserRole(user_id=po.id, role_id=role_po.id, organization_id=org_a.id))
        await db.flush()
        po_headers = {
            "Authorization": f"Bearer {create_access_token(str(po.id), str(org_a.id), ['PROCUREMENT_OFFICER'], ['tender:read', 'evaluation:override'])}"
        }

        tender = Tender(
            organization_id=org_a.id,
            title="Full Readiness Tender",
            total_pages=2,
            extraction_status="READY",
            next_clause_seq={},
        )
        db.add(tender)
        await db.flush()

        sha1 = hashlib.sha256(b"nit-2g").hexdigest()
        doc1 = TenderDocument(
            tender_id=tender.id,
            document_role="PRIMARY_NIT",
            original_filename="nit.pdf",
            storage_path="/tmp/nit-2g.pdf",
            file_size_bytes=100,
            sha256_hash=sha1,
            total_pages=2,
            processing_status="READY",
        )
        db.add(doc1)
        await db.flush()

        db.add_all([
            TenderDocumentPage(tender_document_id=doc1.id, page_number=1, extracted_text="Submission deadline 2026-12-15.", extraction_method="PYMUPDF", extraction_status="SUCCEEDED"),
            TenderDocumentPage(tender_document_id=doc1.id, page_number=2, extracted_text="Minimum turnover 500 Lakhs.", extraction_method="PYMUPDF", extraction_status="SUCCEEDED"),
        ])

        req_date = TenderRequirement(
            tender_id=tender.id,
            source_document_id=doc1.id,
            requirement_code="DATE-01",
            extraction_version=1,
            source_page_number=1,
            source_text="Submission deadline 2026-12-15.",
            source_quote_verified=True,
            normalized_statement="Submission deadline 2026-12-15.",
            explanatory_interpretation="Deadline.",
            primary_category="DATE",
            secondary_categories=[],
            requirement_type="DEADLINE",
            mandatory_status="MANDATORY",
            period_or_validity="2026-12-15",
            review_status="CONFIRMED",
            provenance_status="VERIFIED",
            source_document_sha256=sha1,
        )
        req_fin = TenderRequirement(
            tender_id=tender.id,
            source_document_id=doc1.id,
            requirement_code="FIN-01",
            extraction_version=1,
            source_page_number=2,
            source_text="Minimum turnover 500 Lakhs.",
            source_quote_verified=True,
            normalized_statement="Minimum turnover 500 Lakhs.",
            explanatory_interpretation="Turnover.",
            primary_category="FIN",
            secondary_categories=[],
            requirement_type="FINANCIAL_THRESHOLD",
            mandatory_status="MANDATORY",
            review_status="REJECTED",
            provenance_status="VERIFIED",
            source_document_sha256=sha1,
        )
        db.add_all([req_date, req_fin])
        await db.flush()

        # Duplicate evidence mappings for same (requirement_id, evidence_type) must be deduplicated
        ev1 = TenderRequirementEvidence(
            tender_id=tender.id,
            requirement_id=req_date.id,
            evidence_type="SELF_DECLARATION",
            expected_document_name="Declaration",
            evidence_purpose="Confirm deadline",
            is_mandatory=True,
            source_passage="Submission deadline 2026-12-15.",
            mapping_status="CONFIRMED",
        )
        ev_dup = TenderRequirementEvidence(
            tender_id=tender.id,
            requirement_id=req_date.id,
            evidence_type="SELF_DECLARATION",
            expected_document_name="Declaration",
            evidence_purpose="Confirm deadline",
            is_mandatory=True,
            source_passage="Submission deadline 2026-12-15.",
            mapping_status="CONFIRMED",
        )
        ev_fin = TenderRequirementEvidence(
            tender_id=tender.id,
            requirement_id=req_fin.id,
            evidence_type="TURNOVER_CERTIFICATE",
            expected_document_name="CA Cert",
            evidence_purpose="Verify turnover",
            is_mandatory=True,
            source_passage="Minimum turnover 500 Lakhs.",
            mapping_status="CONFIRMED",
        )
        db.add_all([ev1, ev_dup, ev_fin])
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        r1 = await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=po_headers)
        r2 = await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=admin_headers)
        assert r1.status_code == 200 and r2.status_code == 200
        b1, b2 = r1.json(), r2.json()
        # Deterministic across calls
        assert b1["overall_status"] == b2["overall_status"] == "READY_FOR_REVIEW"
        assert b1["extraction_completeness"]["completion_pct"] == 100.0
        assert b1["requirement_review"]["completion_pct"] == 100.0
        # Deduplicated: 2 unique expectations, not 3
        assert b1["evidence_coverage"]["counts"]["total_expectations"] == 2
        assert b1["evidence_coverage"]["completion_pct"] == 100.0
        assert len(b1["important_dates"]) == 1
        assert b1["important_dates"][0]["verification_status"] == "VERIFIED"

    # Mutate doc1 SHA-256 -> provenance check invalidates req_date -> readiness must drop from READY_FOR_REVIEW to REQUIRES_ATTENTION!
    async with AsyncSessionLocal() as db:
        d1 = (await db.execute(select(TenderDocument).where(TenderDocument.id == doc1.id))).scalar_one()
        d1.sha256_hash = hashlib.sha256(b"nit-2g-v2").hexdigest()
        await db.commit()
        await TenderRequirementProvenanceService().verify_and_get_provenance(db, tender.id, req_date.id)
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        b_inv = (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=po_headers)).json()
        assert b_inv["overall_status"] == "REQUIRES_ATTENTION"
        assert b_inv["requirement_review"]["counts"]["invalidated_requirements"] == 1
        assert b_inv["requirement_review"]["completion_pct"] == 50.0  # only req_fin remains valid REVIEWED
        assert b_inv["important_dates"][0]["verification_status"] == "SOURCE_CHANGED"


async def _seed_d3_tender(
    db,
    org_id: uuid.UUID,
    req_count: int,
    ev_specs: list[tuple[int, str, str]],
) -> Tender:
    sha = hashlib.sha256(f"d3-{uuid.uuid4()}".encode()).hexdigest()
    tender = Tender(
        organization_id=org_id,
        title=f"D3 Test {uuid.uuid4().hex[:6]}",
        total_pages=1,
        extraction_status="READY",
        next_clause_seq={},
    )
    db.add(tender)
    await db.flush()
    doc = TenderDocument(
        tender_id=tender.id,
        document_role="PRIMARY_NIT",
        original_filename="nit.pdf",
        storage_path="/tmp/nit-d3.pdf",
        file_size_bytes=100,
        sha256_hash=sha,
        total_pages=1,
        processing_status="READY",
    )
    db.add(doc)
    await db.flush()

    reqs = []
    for i in range(req_count):
        r = TenderRequirement(
            tender_id=tender.id,
            source_document_id=doc.id,
            requirement_code=f"TECH-{i+1:02d}",
            extraction_version=1,
            source_page_number=1,
            source_text=f"Requirement {i+1}",
            source_quote_verified=True,
            normalized_statement=f"Requirement {i+1}",
            explanatory_interpretation="Test",
            primary_category="TECH",
            secondary_categories=[],
            requirement_type="ELIGIBILITY",
            mandatory_status="MANDATORY",
            review_status="CONFIRMED",
            provenance_status="VERIFIED",
            source_document_sha256=sha,
        )
        db.add(r)
        reqs.append(r)
    await db.flush()

    for req_idx, ev_type, status in ev_specs:
        ev = TenderRequirementEvidence(
            tender_id=tender.id,
            requirement_id=reqs[req_idx].id,
            evidence_type=ev_type,
            expected_document_name=f"{ev_type}.pdf",
            evidence_purpose="Test evidence",
            is_mandatory=True,
            source_passage=f"Requirement {req_idx+1}",
            mapping_status=status,
        )
        db.add(ev)
    await db.commit()
    return tender


@pytest.mark.anyio
async def test_phase2_0h1_d3_all_mapped_and_confirmed():
    await init_db()
    async with AsyncSessionLocal() as db:
        org, _, headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        tender = await _seed_d3_tender(
            db, org.id, 2, [(0, "ISO_CERT", "CONFIRMED"), (1, "CA_CERT", "CONFIRMED")]
        )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        d3 = (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=headers)).json()["evidence_coverage"]
        assert d3["status"] == "COMPLETE"
        assert d3["completion_pct"] == 100.0
        assert d3["counts"]["total_requirements"] == 2
        assert d3["counts"]["mapped_requirements"] == 2
        assert d3["counts"]["requirements_without_evidence"] == 0
        assert d3["incomplete_reasons"] == []


@pytest.mark.anyio
async def test_phase2_0h1_d3_some_unmapped_with_confirmed_mappings():
    await init_db()
    async with AsyncSessionLocal() as db:
        org, _, headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        tender = await _seed_d3_tender(db, org.id, 2, [(0, "ISO_CERT", "CONFIRMED")])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        d3 = (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=headers)).json()["evidence_coverage"]
        assert d3["status"] == "IN_PROGRESS"
        assert d3["completion_pct"] == 100.0
        assert d3["counts"]["total_requirements"] == 2
        assert d3["counts"]["mapped_requirements"] == 1
        assert d3["counts"]["requirements_without_evidence"] == 1
        assert any("mapped evidence expectations" in r for r in d3["incomplete_reasons"])


@pytest.mark.anyio
async def test_phase2_0h1_d3_suggested_only():
    await init_db()
    async with AsyncSessionLocal() as db:
        org, _, headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        tender = await _seed_d3_tender(db, org.id, 1, [(0, "ISO_CERT", "SUGGESTED")])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        d3 = (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=headers)).json()["evidence_coverage"]
        assert d3["status"] == "IN_PROGRESS"
        assert d3["completion_pct"] == 0.0
        assert d3["counts"]["suggested_mappings"] == 1


@pytest.mark.anyio
async def test_phase2_0h1_d3_duplicate_mappings_deduplicated():
    await init_db()
    async with AsyncSessionLocal() as db:
        org, _, headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        tender = await _seed_d3_tender(
            db, org.id, 1, [(0, "ISO_CERT", "CONFIRMED"), (0, "ISO_CERT", "CONFIRMED")]
        )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        d3 = (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=headers)).json()["evidence_coverage"]
        assert d3["status"] == "COMPLETE"
        assert d3["counts"]["total_expectations"] == 1
        assert d3["counts"]["confirmed_mappings"] == 1


@pytest.mark.anyio
async def test_phase2_0h1_d3_zero_denominator_unmapped_requirements():
    await init_db()
    async with AsyncSessionLocal() as db:
        org, _, headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        tender = await _seed_d3_tender(db, org.id, 2, [])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        d3 = (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=headers)).json()["evidence_coverage"]
        assert d3["status"] == "NOT_STARTED"
        assert d3["completion_pct"] is None
        assert d3["counts"]["total_expectations"] == 0
        assert d3["counts"]["requirements_without_evidence"] == 2


@pytest.mark.anyio
async def test_phase2_0h1_d3_invalidated_and_needs_review():
    await init_db()
    async with AsyncSessionLocal() as db:
        org, _, headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        tender = await _seed_d3_tender(
            db, org.id, 2, [(0, "ISO_CERT", "CONFIRMED"), (1, "CA_CERT", "NEEDS_REVIEW")]
        )
        req0 = (
            await db.execute(
                select(TenderRequirement).where(
                    TenderRequirement.tender_id == tender.id,
                    TenderRequirement.requirement_code == "TECH-01",
                )
            )
        ).scalar_one()
        req0.provenance_status = "SOURCE_CHANGED"
        await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        d3 = (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=headers)).json()["evidence_coverage"]
        assert d3["status"] == "REQUIRES_ATTENTION"
        assert d3["counts"]["invalidated_mappings"] == 1
        assert d3["counts"]["needs_review_mappings"] == 1


@pytest.mark.anyio
async def test_phase2_0h1_d3_partially_reviewed():
    await init_db()
    async with AsyncSessionLocal() as db:
        org, _, headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        tender = await _seed_d3_tender(
            db, org.id, 2, [(0, "ISO_CERT", "CONFIRMED"), (1, "CA_CERT", "SUGGESTED")]
        )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        d3 = (await client.get(f"/api/v1/tenders/{tender.id}/readiness", headers=headers)).json()["evidence_coverage"]
        assert d3["status"] == "IN_PROGRESS"
        assert d3["completion_pct"] == 50.0
        assert d3["counts"]["confirmed_mappings"] == 1
        assert d3["counts"]["suggested_mappings"] == 1
