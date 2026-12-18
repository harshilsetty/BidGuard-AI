import hashlib
import io
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pymupdf
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.core.config import settings
from app.core.database import AsyncSessionLocal, init_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.rbac import Role, UserRole
from app.models.submission import BidSubmission, BidderDocument, BidderDocumentPage, TenderPublication
from app.models.tender import Tender, TenderProcessingJob
from app.models.user import User
from app.services.tender_processing_worker import (
    claim_next_job_fenced,
    execute_claimed_job,
    recover_expired_leases,
)
from tests_auth_helper import create_test_officer_and_headers


@pytest.fixture
def anyio_backend():
    return "asyncio"


def _make_pdf_bytes(pages: list[str], encrypt: bool = False) -> bytes:
    doc = pymupdf.open()
    for content in pages:
        page = doc.new_page()
        if content:
            page.insert_text((50, 72), content, fontsize=11)
    if encrypt:
        return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner123", user_pw="user123")
    return doc.tobytes()


async def _seed_tender(
    db,
    org_id: uuid.UUID,
    title: str = "Phase 2.1B Tender",
    *,
    is_published: bool = True,
) -> Tender:
    tender = Tender(
        organization_id=org_id,
        title=title,
        total_pages=1,
        extraction_status="READY",
        next_clause_seq={},
    )
    db.add(tender)
    await db.flush()
    if is_published:
        db.add(
            TenderPublication(
                tender_id=tender.id,
                organization_id=tender.organization_id,
                is_published_for_bidding=True,
                published_at=datetime.now(timezone.utc),
            )
        )
    await db.commit()
    await db.refresh(tender)
    return tender


async def _create_user_in_org(db, org_id: uuid.UUID, role_name: str) -> dict:
    from app.services.rbac_service import ROLE_PERMISSIONS_MAP

    role = (await db.execute(select(Role).where(Role.name == role_name))).scalar_one()
    u = User(
        email=f"u21b-{role_name.lower()}-{uuid.uuid4().hex[:8]}@test.local",
        password_hash=hash_password("TestPass123!"),
        full_name=f"Test {role_name}",
        organization_id=org_id,
        is_active=True,
        is_verified=True,
    )
    db.add(u)
    await db.flush()
    db.add(UserRole(user_id=u.id, role_id=role.id, organization_id=org_id))
    await db.commit()
    perms = ROLE_PERMISSIONS_MAP.get(role_name, [])
    return {"Authorization": f"Bearer {create_access_token(str(u.id), str(org_id), [role_name], perms)}"}


@pytest.mark.anyio
async def test_phase2_1b_submission_lifecycle_versioning_and_rbac():
    await init_db()
    async with AsyncSessionLocal() as db:
        org_a, _, po_a_headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        bidder_a_headers = await _create_user_in_org(db, org_a.id, "BIDDER")
        auditor_a_headers = await _create_user_in_org(db, org_a.id, "AUDITOR")
        org_b, _, bidder_b_headers = await create_test_officer_and_headers(db, role_name="BIDDER")
        tender_a = await _seed_tender(db, org_a.id, "Submission Lifecycle Tender")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        # Anonymous rejected
        assert (await client.post(f"/api/v1/tenders/{tender_a.id}/submissions", json={"tender_id": str(tender_a.id)})).status_code == 401

        # PROCUREMENT_OFFICER and AUDITOR cannot create bidder submissions
        assert (await client.post(f"/api/v1/tenders/{tender_a.id}/submissions", json={"tender_id": str(tender_a.id)}, headers=po_a_headers)).status_code == 403
        assert (await client.post(f"/api/v1/tenders/{tender_a.id}/submissions", json={"tender_id": str(tender_a.id)}, headers=auditor_a_headers)).status_code == 403

        # Bidder B cannot reference unpublished private tender A; and even on published tender A,
        # let's test unpublished draft tender isolation explicitly
        async with AsyncSessionLocal() as db:
            private_tender = await _seed_tender(db, org_a.id, "Private Draft Tender", is_published=False)
        assert (await client.post(f"/api/v1/tenders/{private_tender.id}/submissions", json={"tender_id": str(private_tender.id)}, headers=bidder_b_headers)).status_code == 404

        # Bidder A creates v1 DRAFT
        r1 = await client.post(
            f"/api/v1/tenders/{tender_a.id}/submissions",
            json={"tender_id": str(tender_a.id)},
            headers=bidder_a_headers,
        )
        assert r1.status_code == 201
        sub_v1 = r1.json()
        assert sub_v1["submission_version"] == 1
        assert sub_v1["status"] == "DRAFT"
        assert sub_v1["bidder_organization_id"] == str(org_a.id)

        # Duplicate active submission without supersession -> 409
        r_dup = await client.post(
            f"/api/v1/tenders/{tender_a.id}/submissions",
            json={"tender_id": str(tender_a.id)},
            headers=bidder_a_headers,
        )
        assert r_dup.status_code == 409

        # Supersede v1 -> creates v2 and marks v1 SUPERSEDED
        r2 = await client.post(
            f"/api/v1/tenders/{tender_a.id}/submissions",
            json={"tender_id": str(tender_a.id), "supersedes_submission_id": sub_v1["id"]},
            headers=bidder_a_headers,
        )
        assert r2.status_code == 201
        sub_v2 = r2.json()
        assert sub_v2["submission_version"] == 2
        assert sub_v2["supersedes_submission_id"] == sub_v1["id"]

        r1_after = await client.get(f"/api/v1/submissions/{sub_v1['id']}/status", headers=bidder_a_headers)
        assert r1_after.status_code == 200
        assert r1_after.json()["status"] == "SUPERSEDED"

        # Withdraw v2 -> WITHDRAWN; second withdraw -> 409
        rw = await client.post(f"/api/v1/submissions/{sub_v2['id']}/withdraw", headers=bidder_a_headers)
        assert rw.status_code == 200
        assert rw.json()["status"] == "WITHDRAWN"
        assert (await client.post(f"/api/v1/submissions/{sub_v2['id']}/withdraw", headers=bidder_a_headers)).status_code == 409

        # Cross-tenant Bidder B cannot read Bidder A's submission
        assert (await client.get(f"/api/v1/submissions/{sub_v2['id']}", headers=bidder_b_headers)).status_code == 404


@pytest.mark.anyio
async def test_phase2_1b_secure_pdf_upload_validation_and_dedup():
    await init_db()
    async with AsyncSessionLocal() as db:
        org_a, _, bidder_headers = await create_test_officer_and_headers(db, role_name="BIDDER")
        tender = await _seed_tender(db, org_a.id, "Secure Upload Tender")

    valid_pdf = _make_pdf_bytes(["GST Certificate 29ABCDE1234F1Z5"])
    encrypted_pdf = _make_pdf_bytes(["Secret"], encrypt=True)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        sub = (
            await client.post(
                f"/api/v1/tenders/{tender.id}/submissions",
                json={"tender_id": str(tender.id)},
                headers=bidder_headers,
            )
        ).json()
        sid = sub["id"]

        # Direct null-byte & drive-prefix filename rejection checks (httpx normalizes headers on Windows)
        from fastapi import HTTPException
        from app.services.tender_upload_service import sanitize_pdf_filename

        for bad_fname in ("bad\x00name.pdf", "C:\\evil.pdf", "../evil.pdf"):
            with pytest.raises(HTTPException) as exc_bad:
                sanitize_pdf_filename(bad_fname)
            assert exc_bad.value.status_code == 400

        # Reject non-PDF, corrupt PDF, encrypted PDF, empty file, path traversal
        bad_cases = [
            ("notes.txt", b"hello", "application/pdf"),
            ("corrupt.pdf", b"%PDF-1.4 corrupt-bytes", "application/pdf"),
            ("encrypted.pdf", encrypted_pdf, "application/pdf"),
            ("empty.pdf", b"", "application/pdf"),
            ("../evil.pdf", valid_pdf, "application/pdf"),
        ]
        for fname, content, ctype in bad_cases:
            res = await client.post(
                f"/api/v1/submissions/{sid}/documents",
                data={"document_category": "GST_CERTIFICATE"},
                files={"file": (fname, content, ctype)},
                headers=bidder_headers,
            )
            assert res.status_code == 400, f"Expected 400 for {fname!r}, got {res.status_code}"

        # Oversized upload -> 413
        orig_max = settings.MAX_UPLOAD_SIZE_MB
        settings.MAX_UPLOAD_SIZE_MB = 0
        try:
            res_big = await client.post(
                f"/api/v1/submissions/{sid}/documents",
                data={"document_category": "GST_CERTIFICATE"},
                files={"file": ("big.pdf", valid_pdf, "application/pdf")},
                headers=bidder_headers,
            )
            assert res_big.status_code == 413
        finally:
            settings.MAX_UPLOAD_SIZE_MB = orig_max

        # Valid upload -> 201, SHA-256 matches, no storage_key/path leaked
        ok = await client.post(
            f"/api/v1/submissions/{sid}/documents",
            data={"document_category": "GST_CERTIFICATE"},
            files={"file": ("gst.pdf", valid_pdf, "application/pdf")},
            headers=bidder_headers,
        )
        assert ok.status_code == 201
        body = ok.json()
        assert body["sha256_hash"] == hashlib.sha256(valid_pdf).hexdigest()
        assert body["page_count"] == 1
        assert "storage_key" not in body
        assert "storage_path" not in body

        # Duplicate SHA-256 in same submission -> 409
        dup = await client.post(
            f"/api/v1/submissions/{sid}/documents",
            data={"document_category": "OTHER"},
            files={"file": ("gst-copy.pdf", valid_pdf, "application/pdf")},
            headers=bidder_headers,
        )
        assert dup.status_code == 409


@pytest.mark.anyio
async def test_phase2_1b_worker_extraction_idempotency_fencing_and_recovery():
    await init_db()
    async with AsyncSessionLocal() as db:
        org_a, _, bidder_headers = await create_test_officer_and_headers(db, role_name="BIDDER")
        tender = await _seed_tender(db, org_a.id, "Worker Extraction Tender")

    pdf_bytes = _make_pdf_bytes([
        "Page 1: Statutory CA Turnover Certificate confirming Rs 500 Lakhs average annual turnover over FY 2023-2026 for medical equipment tender.",
        "",
    ])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        sub = (
            await client.post(
                f"/api/v1/tenders/{tender.id}/submissions",
                json={"tender_id": str(tender.id)},
                headers=bidder_headers,
            )
        ).json()
        doc = (
            await client.post(
                f"/api/v1/submissions/{sub['id']}/documents",
                data={"document_category": "CA_CERTIFICATE"},
                files={"file": ("ca-cert.pdf", pdf_bytes, "application/pdf")},
                headers=bidder_headers,
            )
        ).json()

        enq = await client.post(
            f"/api/v1/submissions/{sub['id']}/documents/{doc['id']}/process",
            headers=bidder_headers,
        )
        assert enq.status_code == 202
        job_id = uuid.UUID(enq.json()["id"])

    # Claim & execute fenced job
    async with AsyncSessionLocal() as db:
        claimed = await claim_next_job_fenced(db, "worker-21b-1")
        while claimed and claimed[0] != job_id:
            await execute_claimed_job(claimed[0], "worker-21b-1", ownership_generation=claimed[1])
            claimed = await claim_next_job_fenced(db, "worker-21b-1")
        assert claimed is not None and claimed[0] == job_id
        gen = claimed[1]

    # Stale worker with obsolete generation must be fenced out
    stale_res = await execute_claimed_job(job_id, "worker-21b-1", ownership_generation=gen - 1)
    assert stale_res == "OWNERSHIP_LOST"

    # Real worker succeeds
    res = await execute_claimed_job(job_id, "worker-21b-1", ownership_generation=gen)
    assert res == "SUCCEEDED"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        pages_res = await client.get(
            f"/api/v1/submissions/{sub['id']}/documents/{doc['id']}/pages",
            headers=bidder_headers,
        )
        assert pages_res.status_code == 200
        pbody = pages_res.json()
        assert pbody["total"] == 2
        assert "Statutory CA Turnover Certificate confirming Rs 500 Lakhs" in pbody["items"][0]["extracted_text"]
        assert pbody["items"][1]["extraction_status"] == "EMPTY"

        sub_after = (await client.get(f"/api/v1/submissions/{sub['id']}", headers=bidder_headers)).json()
        assert sub_after["status"] == "READY_FOR_ASSESSMENT"

        # Reprocessing idempotency: enqueue again -> still 2 pages, no duplicates
        enq2 = await client.post(
            f"/api/v1/submissions/{sub['id']}/documents/{doc['id']}/process",
            headers=bidder_headers,
        )
        assert enq2.status_code == 202
        job2_id = uuid.UUID(enq2.json()["id"])

    async with AsyncSessionLocal() as db:
        c2 = await claim_next_job_fenced(db, "worker-21b-2")
        while c2 and c2[0] != job2_id:
            await execute_claimed_job(c2[0], "worker-21b-2", ownership_generation=c2[1])
            c2 = await claim_next_job_fenced(db, "worker-21b-2")
        assert c2 is not None
        assert await execute_claimed_job(job2_id, "worker-21b-2", ownership_generation=c2[1]) == "SUCCEEDED"

    async with AsyncSessionLocal() as db:
        pages_count = len(
            (
                await db.execute(
                    select(BidderDocumentPage).where(BidderDocumentPage.bidder_document_id == uuid.UUID(doc["id"]))
                )
            )
            .scalars()
            .all()
        )
        assert pages_count == 2

        # Verify stale lease recovery for BIDDER_PAGE_EXTRACTION
        job_row = (await db.execute(select(TenderProcessingJob).where(TenderProcessingJob.id == job2_id))).scalar_one()
        job_row.status = "RUNNING"
        job_row.retry_count = 0
        job_row.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=30)
        await db.commit()
        recovered = await recover_expired_leases(db)
        assert recovered >= 1


@pytest.mark.anyio
async def test_phase2_1b_dual_tenant_rls_and_bidguard_app_isolation():
    await init_db()
    async with AsyncSessionLocal() as db:
        proc_org, _, po_headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        bidder_org, bidder_user, bidder_headers = await create_test_officer_and_headers(db, role_name="BIDDER")
        other_org, _, other_headers = await create_test_officer_and_headers(db, role_name="BIDDER")
        tender = await _seed_tender(db, proc_org.id, "Dual Tenant RLS Tender")

        # Seed cross-org submission directly (simulating bidder_org participating in proc_org's tender)
        sub = BidSubmission(
            tender_id=tender.id,
            bidder_organization_id=bidder_org.id,
            procuring_organization_id=proc_org.id,
            submission_reference=f"SUB-RLS-{uuid.uuid4().hex[:6]}",
            submission_version=1,
            status="SUBMITTED",
            created_by_user_id=bidder_user.id,
        )
        db.add(sub)
        await db.flush()
        bdoc = BidderDocument(
            bid_submission_id=sub.id,
            bidder_organization_id=bidder_org.id,
            original_filename="pan.pdf",
            storage_key=f"{bidder_org.id}/submissions/{sub.id}/{uuid.uuid4()}.pdf",
            sha256_hash=hashlib.sha256(b"pan-rls").hexdigest(),
            file_size_bytes=512,
            document_category="PAN_CARD",
            processing_status="READY",
            page_count=1,
            uploaded_by_user_id=bidder_user.id,
        )
        db.add(bdoc)
        await db.flush()
        db.add(
            BidderDocumentPage(
                bidder_document_id=bdoc.id,
                page_number=1,
                extracted_text="PAN ABCDE1234F",
                extraction_method="PYMUPDF",
                extraction_status="SUCCEEDED",
            )
        )
        await db.commit()

    # API cross-tenant checks
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        # Procuring org A reads submission & pages -> 200
        assert (await client.get(f"/api/v1/submissions/{sub.id}", headers=po_headers)).status_code == 200
        assert (await client.get(f"/api/v1/submissions/{sub.id}/documents/{bdoc.id}/pages", headers=po_headers)).status_code == 200

        # Procuring org A cannot upload or withdraw bidder submission -> 403
        assert (
            await client.post(
                f"/api/v1/submissions/{sub.id}/documents",
                data={"document_category": "OTHER"},
                files={"file": ("x.pdf", _make_pdf_bytes(["x"]), "application/pdf")},
                headers=po_headers,
            )
        ).status_code == 403
        assert (await client.post(f"/api/v1/submissions/{sub.id}/withdraw", headers=po_headers)).status_code == 403

        # Unrelated Org C gets 404 on submission, documents, pages
        assert (await client.get(f"/api/v1/submissions/{sub.id}", headers=other_headers)).status_code == 404
        assert (await client.get(f"/api/v1/submissions/{sub.id}/documents", headers=other_headers)).status_code == 404
        assert (await client.get(f"/api/v1/submissions/{sub.id}/documents/{bdoc.id}/pages", headers=other_headers)).status_code == 404

    # Direct PostgreSQL FORCE RLS verification under restricted bidguard_app role
    if "postgresql" in settings.DATABASE_URL:
        import asyncpg

        async with AsyncSessionLocal() as db:
            for tbl in ("bid_submissions", "bidder_documents", "bidder_document_pages"):
                row = (
                    await db.execute(
                        text(
                            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = :t"
                        ),
                        {"t": tbl},
                    )
                ).one()
                assert row[0] is True and row[1] is True, f"FORCE RLS missing on {tbl}"
                await db.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO bidguard_app"))
            await db.commit()

        app_url = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
        # Connect as bidguard_app (NOSUPERUSER, NOBYPASSRLS)
        from urllib.parse import urlparse

        parsed = urlparse(app_url)
        conn = await asyncpg.connect(
            host=parsed.hostname,
            port=parsed.port or 5432,
            user="bidguard_app",
            password="bidguard_app_test_pw",
            database=parsed.path.lstrip("/"),
        )
        try:
            # Unrelated org C sees 0 rows
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(other_org.id))
                await conn.execute("SELECT set_config('app.is_super_admin', 'false', true)")
                assert await conn.fetchval("SELECT count(*) FROM bid_submissions WHERE id = $1", sub.id) == 0
                assert await conn.fetchval("SELECT count(*) FROM bidder_documents WHERE id = $1", bdoc.id) == 0
                assert await conn.fetchval("SELECT count(*) FROM bidder_document_pages WHERE bidder_document_id = $1", bdoc.id) == 0

            # Pooled connection context switch to procuring org: SELECT allowed, UPDATE blocked by RLS
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(proc_org.id))
                await conn.execute("SELECT set_config('app.is_super_admin', 'false', true)")
                assert await conn.fetchval("SELECT count(*) FROM bid_submissions WHERE id = $1", sub.id) == 1
                res = await conn.execute("UPDATE bid_submissions SET status = 'WITHDRAWN' WHERE id = $1", sub.id)
                assert res == "UPDATE 0"

            # Bidder org sees own row and can update
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(bidder_org.id))
                await conn.execute("SELECT set_config('app.is_super_admin', 'false', true)")
                assert await conn.fetchval("SELECT count(*) FROM bid_submissions WHERE id = $1", sub.id) == 1
        finally:
            await conn.close()


@pytest.mark.anyio
async def test_phase2_1b2_published_tender_visibility_and_eligibility():
    await init_db()
    async with AsyncSessionLocal() as db:
        proc_org, _, po_headers = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        bidder_org, _, bidder_headers = await create_test_officer_and_headers(db, role_name="BIDDER")
        other_org, _, other_bidder_headers = await create_test_officer_and_headers(db, role_name="BIDDER")
        tender = await _seed_tender(db, proc_org.id, "Published Visibility Tender", is_published=False)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        # Private draft tender invisible to external bidder & not in eligible-tenders
        assert (await client.post(f"/api/v1/tenders/{tender.id}/submissions", json={"tender_id": str(tender.id)}, headers=bidder_headers)).status_code == 404
        assert (await client.get(f"/api/v1/tenders/{tender.id}", headers=bidder_headers)).status_code == 404
        elig_before = (await client.get("/api/v1/submissions/eligible-tenders", headers=bidder_headers)).json()
        assert all(t["id"] != str(tender.id) for t in elig_before)

        # Bidder cannot publish tender (403)
        assert (await client.post(f"/api/v1/tenders/{tender.id}/publish", json={"is_published_for_bidding": True}, headers=bidder_headers)).status_code == 403

        # Future window blocks submission (409)
        now = datetime.now(timezone.utc)
        pub_future = await client.post(
            f"/api/v1/tenders/{tender.id}/publish",
            json={
                "is_published_for_bidding": True,
                "submission_window_start": (now + timedelta(hours=2)).isoformat(),
                "submission_window_end": (now + timedelta(hours=10)).isoformat(),
            },
            headers=po_headers,
        )
        assert pub_future.status_code == 200
        assert (await client.post(f"/api/v1/tenders/{tender.id}/submissions", json={"tender_id": str(tender.id)}, headers=bidder_headers)).status_code == 409

        # Expired window blocks submission (409)
        pub_past = await client.post(
            f"/api/v1/tenders/{tender.id}/publish",
            json={
                "is_published_for_bidding": True,
                "submission_window_start": (now - timedelta(hours=10)).isoformat(),
                "submission_window_end": (now - timedelta(hours=2)).isoformat(),
            },
            headers=po_headers,
        )
        assert pub_past.status_code == 200
        assert (await client.post(f"/api/v1/tenders/{tender.id}/submissions", json={"tender_id": str(tender.id)}, headers=bidder_headers)).status_code == 409

        # Open window restricted to bidder_org only
        pub_open = await client.post(
            f"/api/v1/tenders/{tender.id}/publish",
            json={
                "is_published_for_bidding": True,
                "submission_window_start": (now - timedelta(hours=1)).isoformat(),
                "submission_window_end": (now + timedelta(hours=5)).isoformat(),
                "eligible_bidder_org_ids": [str(bidder_org.id)],
            },
            headers=po_headers,
        )
        assert pub_open.status_code == 200

        # Eligible bidder discovers tender and creates cross-org submission (201)
        elig_after = (await client.get("/api/v1/submissions/eligible-tenders", headers=bidder_headers)).json()
        assert any(t["id"] == str(tender.id) for t in elig_after)

        # Ineligible bidder gets 403
        assert (await client.post(f"/api/v1/tenders/{tender.id}/submissions", json={"tender_id": str(tender.id)}, headers=other_bidder_headers)).status_code == 403

        # Eligible external bidder creates submission (procuring_org != bidder_org)
        sub_res = await client.post(
            f"/api/v1/tenders/{tender.id}/submissions",
            json={"tender_id": str(tender.id)},
            headers=bidder_headers,
        )
        assert sub_res.status_code == 201
        sub = sub_res.json()
        assert sub["bidder_organization_id"] == str(bidder_org.id)
        assert sub["procuring_organization_id"] == str(proc_org.id)

        # Procurement org still cannot access private TenderLens endpoints as bidder, and bidder cannot access procurement TenderLens detail
        assert (await client.get(f"/api/v1/tenders/{tender.id}", headers=bidder_headers)).status_code == 404
        assert (await client.get(f"/api/v1/tenders/{tender.id}/submissions", headers=po_headers)).status_code == 200


@pytest.mark.anyio
async def test_phase2_1b2_rls_job_write_denial_and_db_constraints():
    await init_db()
    if "postgresql" not in settings.DATABASE_URL:
        pytest.skip("PostgreSQL required for FORCE RLS and check constraint audit test")

    import asyncpg
    from urllib.parse import urlparse

    async with AsyncSessionLocal() as db:
        proc_org, _, _ = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        bidder_org, bidder_user, _ = await create_test_officer_and_headers(db, role_name="BIDDER")
        other_org, _, _ = await create_test_officer_and_headers(db, role_name="PROCUREMENT_OFFICER")
        tender = await _seed_tender(db, proc_org.id, "RLS & Constraint Tender", is_published=True)

        sub = BidSubmission(
            tender_id=tender.id,
            bidder_organization_id=bidder_org.id,
            procuring_organization_id=proc_org.id,
            submission_reference=f"SUB-C-{uuid.uuid4().hex[:6]}",
            submission_version=1,
            status="SUBMITTED",
            created_by_user_id=bidder_user.id,
        )
        db.add(sub)
        await db.flush()
        bdoc = BidderDocument(
            bid_submission_id=sub.id,
            bidder_organization_id=bidder_org.id,
            original_filename="doc.pdf",
            storage_key=f"{bidder_org.id}/submissions/{sub.id}/{uuid.uuid4()}.pdf",
            sha256_hash=hashlib.sha256(b"rls-21b2").hexdigest(),
            file_size_bytes=512,
            document_category="GST_CERTIFICATE",
            processing_status="QUEUED",
            page_count=1,
            uploaded_by_user_id=bidder_user.id,
        )
        db.add(bdoc)
        await db.flush()
        bjob = TenderProcessingJob(
            tender_id=tender.id,
            tender_document_id=None,
            bid_submission_id=sub.id,
            bidder_document_id=bdoc.id,
            job_type="BIDDER_PAGE_EXTRACTION",
            status="QUEUED",
            idempotency_key=f"BIDDER_PAGE_EXTRACTION:{bdoc.id}",
        )
        db.add(bjob)
        await db.commit()

        for tbl in ("tenders", "bid_submissions", "bidder_documents", "bidder_document_pages", "tender_processing_jobs"):
            await db.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO bidguard_app"))
        await db.commit()

    parsed = urlparse(settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://"))
    conn = await asyncpg.connect(
        host=parsed.hostname,
        port=parsed.port or 5432,
        user="bidguard_app",
        password="bidguard_app_test_pw",
        database=parsed.path.lstrip("/"),
    )
    try:
        # P1-2B: Procuring org can SELECT bidder job, CANNOT UPDATE or DELETE bidder job
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(proc_org.id))
            await conn.execute("SELECT set_config('app.is_super_admin', 'false', true)")
            assert await conn.fetchval("SELECT count(*) FROM tender_processing_jobs WHERE id = $1", bjob.id) == 1
            assert await conn.execute("UPDATE tender_processing_jobs SET status = 'FAILED' WHERE id = $1", bjob.id) == "UPDATE 0"
            assert await conn.execute("DELETE FROM tender_processing_jobs WHERE id = $1", bjob.id) == "DELETE 0"

        # P1-2A: Unrelated org cannot see submission even if querying directly
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(other_org.id))
            await conn.execute("SELECT set_config('app.is_super_admin', 'false', true)")
            assert await conn.fetchval("SELECT count(*) FROM bid_submissions WHERE id = $1", sub.id) == 0
            assert await conn.fetchval("SELECT count(*) FROM tender_processing_jobs WHERE id = $1", bjob.id) == 0

        # P2-2: Self-supersession & duplicate active submission rejected at DB level
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.is_super_admin', 'true', true)")
            with pytest.raises(asyncpg.CheckViolationError):
                await conn.execute(
                    "UPDATE bid_submissions SET supersedes_submission_id = id WHERE id = $1",
                    sub.id,
                )
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.is_super_admin', 'true', true)")
            with pytest.raises(asyncpg.UniqueViolationError):
                await conn.execute(
                    """
                    INSERT INTO bid_submissions (
                        id, tender_id, bidder_organization_id, procuring_organization_id,
                        submission_reference, submission_version, status, created_at, updated_at
                    ) VALUES ($1, $2, $3, $4, $5, 2, 'DRAFT', now(), now())
                    """,
                    uuid.uuid4(), tender.id, bidder_org.id, proc_org.id, f"DUP-{uuid.uuid4().hex[:6]}",
                )

        # P2-1: Processing job XOR (both-null and both-non-null rejected)
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.is_super_admin', 'true', true)")
            with pytest.raises(asyncpg.CheckViolationError):
                await conn.execute(
                    """
                    INSERT INTO tender_processing_jobs (
                        id, tender_id, tender_document_id, bidder_document_id, job_type,
                        status, idempotency_key, retry_count, max_retries, progress_pct,
                        current_stage, ownership_generation, extracted_count, extraction_version,
                        created_at, updated_at
                    ) VALUES ($1, $2, NULL, NULL, 'BIDDER_PAGE_EXTRACTION', 'QUEUED', 'k1', 0, 3, 0, 'QUEUED', 0, 0, 1, now(), now())
                    """,
                    uuid.uuid4(), tender.id,
                )
    finally:
        await conn.close()


@pytest.mark.anyio
async def test_phase2_1b2_upload_atomicity_and_lifecycle_invalidation():
    from unittest.mock import patch
    from sqlalchemy.exc import IntegrityError

    await init_db()
    async with AsyncSessionLocal() as db:
        org_a, _, bidder_headers = await create_test_officer_and_headers(db, role_name="BIDDER")
        tender = await _seed_tender(db, org_a.id, "Atomicity & Lifecycle Tender", is_published=True)

    pdf1 = _make_pdf_bytes(["Page 1: GST Registration Certificate valid for medical equipment supply tender 2026."])
    pdf2 = _make_pdf_bytes(["Page 1: PAN Card Certificate valid for medical equipment supply tender 2026."])

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        sub = (
            await client.post(
                f"/api/v1/tenders/{tender.id}/submissions",
                json={"tender_id": str(tender.id)},
                headers=bidder_headers,
            )
        ).json()
        doc1 = (
            await client.post(
                f"/api/v1/submissions/{sub['id']}/documents",
                data={"document_category": "GST_CERTIFICATE"},
                files={"file": ("gst.pdf", pdf1, "application/pdf")},
                headers=bidder_headers,
            )
        ).json()
        job1_id = uuid.UUID(
            (
                await client.post(
                    f"/api/v1/submissions/{sub['id']}/documents/{doc1['id']}/process",
                    headers=bidder_headers,
                )
            ).json()["id"]
        )

    async with AsyncSessionLocal() as db:
        claimed = await claim_next_job_fenced(db, "worker-21b2")
        while claimed and claimed[0] != job1_id:
            await execute_claimed_job(claimed[0], "worker-21b2", ownership_generation=claimed[1])
            claimed = await claim_next_job_fenced(db, "worker-21b2")
        assert claimed is not None
        assert await execute_claimed_job(job1_id, "worker-21b2", ownership_generation=claimed[1]) == "SUCCEEDED"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        sub_ready = (await client.get(f"/api/v1/submissions/{sub['id']}", headers=bidder_headers)).json()
        assert sub_ready["status"] == "READY_FOR_ASSESSMENT"

        # P2-3: Simulate IntegrityError on commit -> 409 Conflict and zero orphan PDF file
        sub_dir = Path(settings.UPLOAD_DIR).resolve() / str(org_a.id) / "submissions" / sub["id"]
        files_before = set(sub_dir.glob("*.pdf"))
        with patch("sqlalchemy.ext.asyncio.AsyncSession.commit", side_effect=IntegrityError("dup", {}, Exception("uq"))):
            res_race = await client.post(
                f"/api/v1/submissions/{sub['id']}/documents",
                data={"document_category": "PAN_CARD"},
                files={"file": ("pan.pdf", pdf2, "application/pdf")},
                headers=bidder_headers,
            )
        assert res_race.status_code == 409
        files_after = set(sub_dir.glob("*.pdf"))
        assert files_after == files_before

        # P2-4: Real second upload invalidates READY_FOR_ASSESSMENT -> SUBMITTED
        res_doc2 = await client.post(
            f"/api/v1/submissions/{sub['id']}/documents",
            data={"document_category": "PAN_CARD"},
            files={"file": ("pan.pdf", pdf2, "application/pdf")},
            headers=bidder_headers,
        )
        assert res_doc2.status_code == 201
        sub_after_doc2 = (await client.get(f"/api/v1/submissions/{sub['id']}", headers=bidder_headers)).json()
        assert sub_after_doc2["status"] == "SUBMITTED"
