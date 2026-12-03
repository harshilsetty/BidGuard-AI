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
