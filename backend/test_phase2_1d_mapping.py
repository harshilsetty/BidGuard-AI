import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.organization import Organization
from app.models.rbac import Role, UserRole
from app.models.submission import (
    BidSubmission,
    BidderDocument,
    BidderExtractedEvidence,
    RequirementEvidenceLink,
    TenderPublication,
)
from app.models.tender import Tender, TenderDocument, TenderProcessingJob, TenderRequirement
from app.models.user import User
from app.services.rbac_service import ROLE_PERMISSIONS_MAP, RBACService
from app.services.requirement_evidence_mapper import RequirementEvidenceMapper
import app.services.tender_processing_worker as worker_mod


class _FailingEmbeddingService:
    class _Prov:
        async def embed_texts(self, texts):
            raise RuntimeError("Simulated embedding provider outage")

    provider = _Prov()


class _FakeSemanticEmbeddingService:
    class _Prov:
        async def embed_texts(self, texts):
            vecs = []
            for t in texts:
                tl = t.lower()
                if "gst" in tl or "gstin" in tl:
                    vecs.append([1.0, 0.0, 0.0])
                elif "turnover" in tl:
                    vecs.append([0.0, 1.0, 0.0])
                else:
                    vecs.append([0.0, 0.0, 1.0])
            return vecs

    provider = _Prov()


@pytest.mark.asyncio
async def test_phase2_1d_mapper_matching_conflicts_unmatched_and_fallback():
    tender_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    sub_id = uuid.uuid4()
    org_id = uuid.uuid4()

    req_gst = TenderRequirement(
        id=uuid.uuid4(),
        tender_id=tender_id,
        source_document_id=uuid.uuid4(),
        requirement_code="STAT-01",
        extraction_version=1,
        source_page_number=1,
        source_text="Bidder must submit valid GST registration certificate.",
        source_quote_verified=True,
        normalized_statement="Bidder must submit valid GST registration certificate.",
        explanatory_interpretation="Valid GSTIN registration required.",
        primary_category="STAT",
        requirement_type="DOCUMENT_SUBMISSION",
        mandatory_status="MANDATORY",
        expected_document_or_evidence="GST Registration Certificate",
        updated_at=datetime.now(timezone.utc),
    )
    req_iso = TenderRequirement(
        id=uuid.uuid4(),
        tender_id=tender_id,
        source_document_id=uuid.uuid4(),
        requirement_code="TECH-01",
        extraction_version=1,
        source_page_number=2,
        source_text="Bidder must hold ISO 27001 certification.",
        source_quote_verified=True,
        normalized_statement="Bidder must hold valid ISO 27001 information security certification.",
        explanatory_interpretation="ISO 27001 required.",
        primary_category="TECH",
        requirement_type="CERTIFICATION",
        mandatory_status="MANDATORY",
        expected_document_or_evidence="ISO 27001 Certificate",
        updated_at=datetime.now(timezone.utc),
    )
    req_fin = TenderRequirement(
        id=uuid.uuid4(),
        tender_id=tender_id,
        source_document_id=uuid.uuid4(),
        requirement_code="FIN-01",
        extraction_version=1,
        source_page_number=3,
        source_text="Minimum average annual turnover of INR 10 Crore.",
        source_quote_verified=True,
        normalized_statement="Minimum average annual turnover of INR 10 Crore over 3 years.",
        explanatory_interpretation="Turnover proof required.",
        primary_category="FIN",
        requirement_type="FINANCIAL_THRESHOLD",
        mandatory_status="MANDATORY",
        expected_document_or_evidence="CA Turnover Certificate",
        updated_at=datetime.now(timezone.utc),
    )

    ev_gst = BidderExtractedEvidence(
        id=uuid.uuid4(),
        bid_submission_id=sub_id,
        bidder_document_id=doc_id,
        bidder_organization_id=org_id,
        source_page_number=1,
        evidence_type="GST_CERTIFICATE",
        claim_summary="Valid GST registration certificate for Acme Infra Pvt Ltd",
        extracted_value_json={"gstin": "27AABCU9603R1ZM"},
        source_text="GSTIN 27AABCU9603R1ZM issued to Acme Infra Pvt Ltd",
        source_quote_verified=True,
        source_document_sha256="sha1",
        confidence=0.95,
        extraction_status="EXTRACTED",
        is_superseded=False,
    )
    ev_fin_1 = BidderExtractedEvidence(
        id=uuid.uuid4(),
        bid_submission_id=sub_id,
        bidder_document_id=doc_id,
        bidder_organization_id=org_id,
        source_page_number=2,
        evidence_type="TURNOVER_CERTIFICATE",
        claim_summary="CA certified annual turnover INR 12 Crore",
        extracted_value_json={"turnover": "12 Crore"},
        source_text="Annual turnover INR 12 Crore",
        source_quote_verified=True,
        source_document_sha256="sha1",
        confidence=0.92,
        extraction_status="EXTRACTED",
        is_superseded=False,
    )
    ev_fin_2 = BidderExtractedEvidence(
        id=uuid.uuid4(),
        bid_submission_id=sub_id,
        bidder_document_id=doc_id,
        bidder_organization_id=org_id,
        source_page_number=3,
        evidence_type="TURNOVER_CERTIFICATE",
        claim_summary="CA certified annual turnover INR 8 Crore",
        extracted_value_json={"turnover": "8 Crore"},
        source_text="Annual turnover INR 8 Crore",
        source_quote_verified=True,
        source_document_sha256="sha1",
        confidence=0.90,
        extraction_status="EXTRACTED",
        is_superseded=False,
    )
    ev_unmatched_pan = BidderExtractedEvidence(
        id=uuid.uuid4(),
        bid_submission_id=sub_id,
        bidder_document_id=doc_id,
        bidder_organization_id=org_id,
        source_page_number=4,
        evidence_type="PAN",
        claim_summary="Permanent Account Number AABCU9603R",
        extracted_value_json={"pan": "AABCU9603R"},
        source_text="PAN AABCU9603R",
        source_quote_verified=True,
        source_document_sha256="sha1",
        confidence=0.98,
        extraction_status="EXTRACTED",
        is_superseded=False,
    )

    # 1. Provider failure -> explicit deterministic KEYWORD fallback
    fallback_mapper = RequirementEvidenceMapper(embedding_service=_FailingEmbeddingService(), use_semantic=True)
    links, fallback_used = await fallback_mapper.compute_mappings(
        requirements=[req_gst, req_iso, req_fin],
        evidences=[ev_gst, ev_fin_1, ev_fin_2, ev_unmatched_pan],
    )
    assert fallback_used is True

    gst_links = [l for l in links if l["tender_requirement_id"] == req_gst.id]
    assert len(gst_links) == 1
    assert gst_links[0]["mapping_method"] == "KEYWORD"
    assert gst_links[0]["mapping_status"] in ("MATCHED", "POTENTIAL_MATCH")
    assert gst_links[0]["source_document_id"] == doc_id
    assert gst_links[0]["source_page_number"] == 1
    assert gst_links[0]["source_quote_verified"] is True
    assert "deterministic keyword fallback" in gst_links[0]["matching_rationale"]

    iso_links = [l for l in links if l["tender_requirement_id"] == req_iso.id]
    assert len(iso_links) == 1
    assert iso_links[0]["mapping_status"] == "UNMATCHED"
    assert iso_links[0]["bidder_extracted_evidence_id"] is None

    fin_links = [l for l in links if l["tender_requirement_id"] == req_fin.id]
    assert len(fin_links) == 2
    assert all(l["mapping_status"] == "CONFLICTING" for l in fin_links)

    # 2. Semantic provider succeeds -> SEMANTIC method & strong match
    sem_mapper = RequirementEvidenceMapper(embedding_service=_FakeSemanticEmbeddingService(), use_semantic=True)
    sem_links, sem_fallback = await sem_mapper.compute_mappings(
        requirements=[req_gst],
        evidences=[ev_gst],
    )
    assert sem_fallback is False
    assert sem_links[0]["mapping_method"] == "SEMANTIC"
    assert sem_links[0]["mapping_status"] == "MATCHED"
    assert sem_links[0]["relevance_score"] >= 0.65


@pytest.mark.asyncio
async def test_phase2_1d_worker_idempotency_invalidation_and_rls():
    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        if conn.dialect.name == "sqlite":
            await conn.run_sync(Base.metadata.create_all)
    SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with SessionLocal() as db:
        await RBACService.ensure_system_roles_and_permissions(db)
        org_proc = Organization(name=f"Proc21D-{uuid.uuid4().hex[:6]}", slug=f"p21d-{uuid.uuid4().hex[:8]}", is_active=True)
        org_bid_a = Organization(name=f"BidA21D-{uuid.uuid4().hex[:6]}", slug=f"ba21d-{uuid.uuid4().hex[:8]}", is_active=True)
        org_bid_b = Organization(name=f"BidB21D-{uuid.uuid4().hex[:6]}", slug=f"bb21d-{uuid.uuid4().hex[:8]}", is_active=True)
        db.add_all([org_proc, org_bid_a, org_bid_b])
        await db.flush()

        pw = hash_password("StrongPass!123")
        u_proc = User(email=f"p21d-{uuid.uuid4().hex[:6]}@ex.com", password_hash=pw, full_name="Proc", organization_id=org_proc.id, is_active=True, is_verified=True)
        u_bid_a = User(email=f"ba21d-{uuid.uuid4().hex[:6]}@ex.com", password_hash=pw, full_name="BidA", organization_id=org_bid_a.id, is_active=True, is_verified=True)
        u_bid_b = User(email=f"bb21d-{uuid.uuid4().hex[:6]}@ex.com", password_hash=pw, full_name="BidB", organization_id=org_bid_b.id, is_active=True, is_verified=True)
        db.add_all([u_proc, u_bid_a, u_bid_b])
        await db.flush()

        for usr, rname, oid in [
            (u_proc, "PROCUREMENT_OFFICER", org_proc.id),
            (u_bid_a, "BIDDER", org_bid_a.id),
            (u_bid_b, "BIDDER", org_bid_b.id),
        ]:
            role = (await db.execute(select(Role).where(Role.name == rname))).scalar_one()
            db.add(UserRole(user_id=usr.id, role_id=role.id, organization_id=oid))

        tender = Tender(organization_id=org_proc.id, title="Phase 2.1D Mapping Tender")
        db.add(tender)
        await db.flush()
        db.add(
            TenderPublication(
                tender_id=tender.id,
                organization_id=org_proc.id,
                is_published_for_bidding=True,
                published_at=datetime.now(timezone.utc),
            )
        )
        tdoc = TenderDocument(
            tender_id=tender.id,
            document_role="MAIN_TENDER",
            original_filename="rfp.pdf",
            storage_path="/tmp/rfp.pdf",
            file_size_bytes=1024,
            sha256_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            total_pages=1,
            processing_status="READY",
        )
        db.add(tdoc)
        await db.flush()

        req1 = TenderRequirement(
            tender_id=tender.id,
            source_document_id=tdoc.id,
            requirement_code="STAT-01",
            extraction_version=1,
            source_page_number=1,
            source_text="Submit valid GST certificate.",
            source_quote_verified=True,
            normalized_statement="Bidder must submit valid GST registration certificate.",
            explanatory_interpretation="GST required.",
            primary_category="STAT",
            requirement_type="DOCUMENT_SUBMISSION",
            mandatory_status="MANDATORY",
            expected_document_or_evidence="GST Certificate",
        )
        req2 = TenderRequirement(
            tender_id=tender.id,
            source_document_id=tdoc.id,
            requirement_code="TECH-01",
            extraction_version=1,
            source_page_number=1,
            source_text="Submit ISO 9001 certificate.",
            source_quote_verified=True,
            normalized_statement="Bidder must submit ISO 9001 quality certificate.",
            explanatory_interpretation="ISO 9001 required.",
            primary_category="TECH",
            requirement_type="CERTIFICATION",
            mandatory_status="MANDATORY",
            expected_document_or_evidence="ISO 9001 Certificate",
        )
        db.add_all([req1, req2])
        await db.flush()

        sub = BidSubmission(
            tender_id=tender.id,
            bidder_organization_id=org_bid_a.id,
            procuring_organization_id=org_proc.id,
            submission_reference=f"SUB-{uuid.uuid4().hex[:8]}",
            submission_version=1,
            status="SUBMITTED",
            created_by_user_id=u_bid_a.id,
        )
        db.add(sub)
        await db.flush()

        bdoc = BidderDocument(
            bid_submission_id=sub.id,
            bidder_organization_id=org_bid_a.id,
            original_filename="gst.pdf",
            storage_key=f"{org_bid_a.id}/submissions/{sub.id}/gst.pdf",
            sha256_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            file_size_bytes=512,
            mime_type="application/pdf",
            document_category="GST_CERTIFICATE",
            processing_status="READY",
            page_count=1,
            uploaded_by_user_id=u_bid_a.id,
        )
        db.add(bdoc)
        await db.flush()

        ev1 = BidderExtractedEvidence(
            bid_submission_id=sub.id,
            bidder_document_id=bdoc.id,
            bidder_organization_id=org_bid_a.id,
            source_page_number=1,
            evidence_type="GST_CERTIFICATE",
            claim_summary="GSTIN registration certificate",
            extracted_value_json={"gstin": "27AABCU9603R1ZM"},
            source_text="GSTIN 27AABCU9603R1ZM valid registration certificate",
            source_quote_verified=True,
            source_document_sha256=bdoc.sha256_hash,
            confidence=0.95,
            extraction_status="EXTRACTED",
            is_superseded=False,
        )
        ev_extra = BidderExtractedEvidence(
            bid_submission_id=sub.id,
            bidder_document_id=bdoc.id,
            bidder_organization_id=org_bid_a.id,
            source_page_number=1,
            evidence_type="PAN",
            claim_summary="PAN card copy",
            extracted_value_json={"pan": "AABCU9603R"},
            source_text="PAN AABCU9603R",
            source_quote_verified=True,
            source_document_sha256=bdoc.sha256_hash,
            confidence=0.97,
            extraction_status="EXTRACTED",
            is_superseded=False,
        )
        db.add_all([ev1, ev_extra])
        await db.commit()

        org_proc_id, org_bid_a_id, org_bid_b_id = org_proc.id, org_bid_a.id, org_bid_b.id
        u_proc_id, u_bid_a_id, u_bid_b_id = u_proc.id, u_bid_a.id, u_bid_b.id
        sub_id, req1_id, ev1_id = sub.id, req1.id, ev1.id

    async def override_get_db():
        async with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db

    try:
        tok_proc = create_access_token(str(u_proc_id), str(org_proc_id), ["PROCUREMENT_OFFICER"], ROLE_PERMISSIONS_MAP["PROCUREMENT_OFFICER"])
        tok_bid_a = create_access_token(str(u_bid_a_id), str(org_bid_a_id), ["BIDDER"], ROLE_PERMISSIONS_MAP["BIDDER"])
        tok_bid_b = create_access_token(str(u_bid_b_id), str(org_bid_b_id), ["BIDDER"], ROLE_PERMISSIONS_MAP["BIDDER"])

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            with patch.object(worker_mod.worker_manager, "notify", lambda: None):
                r_map = await ac.post(f"/api/v1/submissions/{sub_id}/map-evidence", headers={"Authorization": f"Bearer {tok_bid_a}"})
                assert r_map.status_code == 202, r_map.text
                job_id = uuid.UUID(r_map.json()["id"])

            with patch.object(worker_mod, "AsyncSessionLocal", SessionLocal):
                async with SessionLocal() as db:
                    j = (await db.execute(select(TenderProcessingJob).where(TenderProcessingJob.id == job_id))).scalar_one()
                    j.status = "RUNNING"
                    j.worker_id = "w-map"
                    j.ownership_generation = 3
                    await db.commit()

                # Stale worker fenced
                assert await worker_mod.execute_claimed_job(job_id, "w-map", ownership_generation=2) == "OWNERSHIP_LOST"
                # Active worker succeeds
                assert await worker_mod.execute_claimed_job(job_id, "w-map", ownership_generation=3) == "SUCCEEDED"

            # Retrieve overview, requirement candidates, unmatched reqs, unmatched evidence
            r_ov = await ac.get(f"/api/v1/submissions/{sub_id}/mappings", headers={"Authorization": f"Bearer {tok_bid_a}"})
            assert r_ov.status_code == 200
            ov = r_ov.json()
            assert ov["total_requirements"] == 2
            assert ov["unmatched_requirement_count"] == 1
            assert ov["unmatched_evidence_count"] >= 1

            r_req = await ac.get(f"/api/v1/submissions/{sub_id}/mappings/requirements/{req1_id}", headers={"Authorization": f"Bearer {tok_proc}"})
            assert r_req.status_code == 200
            assert r_req.json()["overall_mapping_status"] in ("MATCHED", "POTENTIAL_MATCH")

            r_unm_req = await ac.get(f"/api/v1/submissions/{sub_id}/mappings/unmatched-requirements", headers={"Authorization": f"Bearer {tok_bid_a}"})
            assert r_unm_req.status_code == 200 and len(r_unm_req.json()) == 1

            r_unm_ev = await ac.get(f"/api/v1/submissions/{sub_id}/mappings/unmatched-evidence", headers={"Authorization": f"Bearer {tok_bid_a}"})
            assert r_unm_ev.status_code == 200 and len(r_unm_ev.json()) >= 1

            # Rival bidder denied (404)
            r_b = await ac.get(f"/api/v1/submissions/{sub_id}/mappings", headers={"Authorization": f"Bearer {tok_bid_b}"})
            assert r_b.status_code == 404

            # Idempotent recalculation does not create duplicate active links
            with patch.object(worker_mod.worker_manager, "notify", lambda: None):
                r_recalc = await ac.post(f"/api/v1/submissions/{sub_id}/map-evidence?recalculate=true", headers={"Authorization": f"Bearer {tok_proc}"})
                assert r_recalc.status_code == 202
                job2_id = uuid.UUID(r_recalc.json()["id"])

            with patch.object(worker_mod, "AsyncSessionLocal", SessionLocal):
                async with SessionLocal() as db:
                    j2 = (await db.execute(select(TenderProcessingJob).where(TenderProcessingJob.id == job2_id))).scalar_one()
                    j2.status = "RUNNING"
                    j2.worker_id = "w-map"
                    j2.ownership_generation = 2
                    await db.commit()
                assert await worker_mod.execute_claimed_job(job2_id, "w-map", ownership_generation=2) == "SUCCEEDED"

            async with SessionLocal() as db:
                active_links = (await db.execute(select(RequirementEvidenceLink).where(RequirementEvidenceLink.bid_submission_id == sub_id, RequirementEvidenceLink.is_superseded.is_(False)))).scalars().all()
                assert len(active_links) == 2

            # Requirement update invalidation -> is_stale=True
            async with SessionLocal() as db:
                r1_obj = (await db.execute(select(TenderRequirement).where(TenderRequirement.id == req1_id))).scalar_one()
                r1_obj.updated_at = (r1_obj.updated_at or datetime.now(timezone.utc)) + timedelta(seconds=10)
                await db.commit()

            r_stale_ov = await ac.get(f"/api/v1/submissions/{sub_id}/mappings", headers={"Authorization": f"Bearer {tok_bid_a}"})
            assert r_stale_ov.status_code == 200
            req1_grp = [g for g in r_stale_ov.json()["groups"] if g["tender_requirement_id"] == str(req1_id)][0]
            assert req1_grp["is_stale"] is True

            # Superseded evidence invalidation
            async with SessionLocal() as db:
                ev1_obj = (await db.execute(select(BidderExtractedEvidence).where(BidderExtractedEvidence.id == ev1_id))).scalar_one()
                ev1_obj.is_superseded = True
                await db.commit()

            r_sup_ov = await ac.get(f"/api/v1/submissions/{sub_id}/mappings", headers={"Authorization": f"Bearer {tok_bid_a}"})
            assert r_sup_ov.status_code == 200
            req1_grp2 = [g for g in r_sup_ov.json()["groups"] if g["tender_requirement_id"] == str(req1_id)][0]
            assert len(req1_grp2["links"]) == 0

        # PostgreSQL FORCE RLS check under bidguard_app
        if engine.dialect.name == "postgresql":
            app_url = settings.DATABASE_URL.replace("postgres:postgrespassword", "bidguard_app:bidguard_app_test_pw")
            app_engine = create_async_engine(app_url, echo=False)
            AppSession = async_sessionmaker(bind=app_engine, class_=AsyncSession, expire_on_commit=False)
            async with AppSession() as s:
                await s.execute(text("SELECT set_config('app.current_org_id', :oid, true)"), {"oid": str(org_bid_b_id)})
                await s.execute(text("SELECT set_config('app.is_super_admin', 'false', true)"))
                rows_b = (await s.execute(select(RequirementEvidenceLink).where(RequirementEvidenceLink.bid_submission_id == sub_id))).scalars().all()
                assert len(rows_b) == 0
            await app_engine.dispose()
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
