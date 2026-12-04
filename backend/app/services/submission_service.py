import logging
from datetime import datetime, timezone
from typing import Any, List, Optional, Tuple
from uuid import UUID, uuid4

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_authorized_tender
from app.core.config import settings
from app.models.audit import AuditLog
from app.models.submission import (
    BidSubmission,
    BidderDocument,
    BidderDocumentPage,
    BidderExtractedEvidence,
    RequirementEvidenceLink,
    TenderPublication,
)
from app.models.tender import Tender, TenderProcessingJob, TenderRequirement
from app.models.user import User
from app.services.bidder_upload_service import (
    resolve_bidder_storage_path,
    stream_validate_and_store_bidder_pdf,
    validate_bidder_document_category,
)
from app.services.tender_processing_worker import ACTIVE_JOB_STATUSES, worker_manager
from app.services.tender_upload_service import cleanup_stored_file, sanitize_pdf_filename

logger = logging.getLogger(__name__)

VALID_SUBMISSION_TRANSITIONS = {
    "DRAFT": {"SUBMITTED", "WITHDRAWN", "SUPERSEDED"},
    "SUBMITTED": {"PROCESSING", "WITHDRAWN", "SUPERSEDED"},
    "PROCESSING": {"READY_FOR_ASSESSMENT", "PROCESSING_FAILED"},
    "PROCESSING_FAILED": {"PROCESSING", "WITHDRAWN", "SUPERSEDED"},
    "READY_FOR_ASSESSMENT": {"WITHDRAWN", "SUPERSEDED"},
    "WITHDRAWN": set(),
    "SUPERSEDED": set(),
}


def _is_super_admin(user: User) -> bool:
    return "SUPER_ADMIN" in (getattr(user, "live_roles", []) or [])


async def get_authorized_submission(
    submission_id: UUID,
    current_user: User,
    db: AsyncSession,
    *,
    require_bidder_owner: bool = False,
) -> BidSubmission:
    """
    Fetch a BidSubmission and enforce tenant ownership.
    Returns 404 for inaccessible submissions to prevent cross-tenant existence disclosure.
    """
    stmt = (
        select(BidSubmission)
        .where(BidSubmission.id == submission_id)
        .options(selectinload(BidSubmission.documents))
    )
    submission = (await db.execute(stmt)).scalar_one_or_none()
    if not submission:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bid submission not found.",
        )

    if _is_super_admin(current_user):
        return submission

    user_org_id = current_user.organization_id
    if not user_org_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bid submission not found.",
        )

    if require_bidder_owner:
        if submission.bidder_organization_id != user_org_id:
            # Procuring org or unrelated org cannot mutate bidder-owned submission/documents
            if submission.procuring_organization_id == user_org_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only the owning bidder organization may modify this submission.",
                )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bid submission not found.",
            )
    else:
        if user_org_id not in (submission.bidder_organization_id, submission.procuring_organization_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bid submission not found.",
            )

    return submission


def validate_submission_transition(current_status: str, target_status: str) -> None:
    allowed = VALID_SUBMISSION_TRANSITIONS.get(current_status, set())
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid submission lifecycle transition from '{current_status}' to '{target_status}'.",
        )


async def get_tender_for_bidder_submission(
    tender_id: UUID,
    current_user: User,
    db: AsyncSession,
) -> Tender:
    """
    Dedicated bidder-eligibility authorization path (does not weaken get_authorized_tender).
    Verifies tender existence, publication state, active submission window, active bidder org,
    and configured bidder eligibility restrictions.
    """
    if not current_user.organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An active organization membership is required to submit a bid.",
        )

    tender = (await db.execute(select(Tender).where(Tender.id == tender_id))).scalar_one_or_none()
    if not tender:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tender not found.")

    pub = (
        await db.execute(select(TenderPublication).where(TenderPublication.tender_id == tender_id))
    ).scalar_one_or_none()

    is_own_org = tender.organization_id == current_user.organization_id
    if not pub or not pub.is_published_for_bidding:
        if not is_own_org and not _is_super_admin(current_user):
            # Non-disclosing 404 for private draft tenders of other organizations
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tender not found.")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tender is not published for external bidder submissions.",
        )

    now = datetime.now(timezone.utc)
    if pub.submission_window_start is not None:
        win_start = (
            pub.submission_window_start
            if pub.submission_window_start.tzinfo
            else pub.submission_window_start.replace(tzinfo=timezone.utc)
        )
        if now < win_start:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Tender submission window has not opened yet.",
            )
    if pub.submission_window_end is not None:
        win_end = (
            pub.submission_window_end
            if pub.submission_window_end.tzinfo
            else pub.submission_window_end.replace(tzinfo=timezone.utc)
        )
        if now > win_end:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Tender submission window has closed.",
            )

    eligible_ids = pub.eligible_bidder_org_ids
    if eligible_ids:
        allowed = {str(x) for x in eligible_ids}
        if str(current_user.organization_id) not in allowed and not _is_super_admin(current_user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Organization is not eligible to submit a bid for this tender.",
            )

    return tender


async def publish_tender_for_bidding(
    tender_id: UUID,
    current_user: User,
    db: AsyncSession,
    *,
    is_published: bool,
    submission_window_start: Optional[datetime] = None,
    submission_window_end: Optional[datetime] = None,
    eligible_bidder_org_ids: Optional[List[UUID]] = None,
) -> Tuple[Tender, TenderPublication]:
    """Procurement-side publication control (strictly scoped via get_authorized_tender)."""
    tender = await get_authorized_tender(tender_id, current_user, db)
    if submission_window_start and submission_window_end and submission_window_start >= submission_window_end:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="submission_window_start must be earlier than submission_window_end.",
        )

    pub = (
        await db.execute(select(TenderPublication).where(TenderPublication.tender_id == tender.id))
    ).scalar_one_or_none()
    if not pub:
        pub = TenderPublication(tender_id=tender.id, organization_id=tender.organization_id)
        db.add(pub)
    else:
        pub.organization_id = tender.organization_id

    pub.is_published_for_bidding = is_published
    pub.published_at = datetime.now(timezone.utc) if is_published else None
    pub.submission_window_start = submission_window_start
    pub.submission_window_end = submission_window_end
    pub.eligible_bidder_org_ids = (
        [str(x) for x in eligible_bidder_org_ids] if eligible_bidder_org_ids is not None else None
    )
    db.add(
        AuditLog(
            organization_id=tender.organization_id,
            user_id=current_user.id,
            action="TENDER_PUBLICATION_UPDATED",
            target_type="TenderPublication",
            target_id=str(tender.id),
            diff_json={
                "is_published_for_bidding": is_published,
                "eligible_bidder_count": len(pub.eligible_bidder_org_ids) if pub.eligible_bidder_org_ids else None,
            },
        )
    )
    await db.commit()
    await db.refresh(pub)
    return tender, pub


async def list_eligible_published_tenders(
    current_user: User,
    db: AsyncSession,
) -> List[Tuple[Tender, TenderPublication]]:
    """List published tenders visible and eligible for the authenticated bidder organization."""
    rows = (
        await db.execute(
            select(Tender, TenderPublication)
            .join(TenderPublication, TenderPublication.tender_id == Tender.id)
            .where(TenderPublication.is_published_for_bidding.is_(True))
            .order_by(TenderPublication.published_at.desc(), Tender.created_at.desc())
        )
    ).all()
    org_str = str(current_user.organization_id) if current_user.organization_id else None
    if _is_super_admin(current_user):
        return [(t, p) for t, p in rows]
    visible = []
    for t, p in rows:
        if p.eligible_bidder_org_ids:
            if org_str and org_str in {str(x) for x in p.eligible_bidder_org_ids}:
                visible.append((t, p))
        else:
            visible.append((t, p))
    return visible


async def create_bid_submission(
    tender_id: UUID,
    current_user: User,
    db: AsyncSession,
    *,
    supersedes_submission_id: Optional[UUID] = None,
    submission_reference: Optional[str] = None,
) -> BidSubmission:
    """Create a new or superseding BidSubmission for a published, eligible tender."""
    if not current_user.organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="An organization membership is required to create a bid submission.",
        )

    tender = await get_tender_for_bidder_submission(tender_id, current_user, db)
    bidder_org_id = current_user.organization_id
    procuring_org_id = tender.organization_id or bidder_org_id

    max_ver = (
        await db.execute(
            select(func.max(BidSubmission.submission_version)).where(
                BidSubmission.tender_id == tender.id,
                BidSubmission.bidder_organization_id == bidder_org_id,
            )
        )
    ).scalar()
    next_version = int(max_ver or 0) + 1

    if supersedes_submission_id is not None:
        prior = (
            await db.execute(
                select(BidSubmission).where(BidSubmission.id == supersedes_submission_id)
            )
        ).scalar_one_or_none()
        if (
            not prior
            or prior.tender_id != tender.id
            or prior.bidder_organization_id != bidder_org_id
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Superseded submission must belong to the same tender and bidder organization.",
            )
        validate_submission_transition(prior.status, "SUPERSEDED")
        prior.status = "SUPERSEDED"
        prior.superseded_at = datetime.now(timezone.utc)
        await db.flush()
    else:
        # Prevent ambiguous multiple active DRAFT/SUBMITTED submissions without explicit supersession
        active_existing = (
            await db.execute(
                select(BidSubmission.id).where(
                    BidSubmission.tender_id == tender.id,
                    BidSubmission.bidder_organization_id == bidder_org_id,
                    BidSubmission.status.notin_(("WITHDRAWN", "SUPERSEDED")),
                )
            )
        ).scalar_one_or_none()
        if active_existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active submission already exists for this tender; specify supersedes_submission_id to create a new version.",
            )

    ref_clean = (submission_reference or "").strip()
    if not ref_clean:
        ref_clean = f"SUB-{str(tender.id)[:8].upper()}-{str(bidder_org_id)[:6].upper()}-V{next_version}"

    submission = BidSubmission(
        tender_id=tender.id,
        bidder_organization_id=bidder_org_id,
        procuring_organization_id=procuring_org_id,
        submission_reference=ref_clean,
        submission_version=next_version,
        supersedes_submission_id=supersedes_submission_id,
        status="DRAFT",
        created_by_user_id=current_user.id,
    )
    db.add(submission)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Submission reference or version already exists for this tender.",
        )

    db.add(
        AuditLog(
            organization_id=bidder_org_id,
            user_id=current_user.id,
            action="BID_SUBMISSION_CREATED",
            target_type="BidSubmission",
            target_id=str(submission.id),
            diff_json={
                "tender_id": str(tender.id),
                "submission_version": next_version,
                "supersedes_submission_id": str(supersedes_submission_id) if supersedes_submission_id else None,
            },
        )
    )
    await db.commit()
    return await get_authorized_submission(submission.id, current_user, db)


async def list_accessible_submissions(
    current_user: User,
    db: AsyncSession,
    *,
    tender_id: Optional[UUID] = None,
) -> List[BidSubmission]:
    stmt = select(BidSubmission).options(selectinload(BidSubmission.documents)).order_by(BidSubmission.created_at.desc())
    if tender_id is not None:
        stmt = stmt.where(BidSubmission.tender_id == tender_id)
    if not _is_super_admin(current_user):
        org_id = current_user.organization_id
        if not org_id:
            return []
        stmt = stmt.where(
            (BidSubmission.bidder_organization_id == org_id)
            | (BidSubmission.procuring_organization_id == org_id)
        )
    return list((await db.execute(stmt)).scalars().all())


async def withdraw_bid_submission(
    submission_id: UUID,
    current_user: User,
    db: AsyncSession,
) -> BidSubmission:
    submission = await get_authorized_submission(
        submission_id, current_user, db, require_bidder_owner=True
    )
    validate_submission_transition(submission.status, "WITHDRAWN")
    prev_status = submission.status
    submission.status = "WITHDRAWN"
    submission.withdrawn_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            organization_id=submission.bidder_organization_id,
            user_id=current_user.id,
            action="BID_SUBMISSION_WITHDRAWN",
            target_type="BidSubmission",
            target_id=str(submission.id),
            diff_json={"previous_status": prev_status, "new_status": "WITHDRAWN"},
        )
    )
    await db.commit()
    return await get_authorized_submission(submission.id, current_user, db)


async def upload_bidder_document(
    submission_id: UUID,
    file: UploadFile,
    document_category: str,
    current_user: User,
    db: AsyncSession,
) -> BidderDocument:
    # Lock submission row on PostgreSQL to serialize status invalidation against worker finalization
    is_pg = bool(db.bind and db.bind.dialect.name == "postgresql")
    submission = await get_authorized_submission(
        submission_id, current_user, db, require_bidder_owner=True
    )
    if is_pg:
        submission = (
            await db.execute(
                select(BidSubmission)
                .where(BidSubmission.id == submission.id)
                .with_for_update()
            )
        ).scalar_one()

    if submission.status in ("WITHDRAWN", "SUPERSEDED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot upload documents to a submission in '{submission.status}' state.",
        )

    cat_clean = validate_bidder_document_category(document_category)
    safe_filename = sanitize_pdf_filename(file.filename)
    doc_id = uuid4()
    dest_path, rel_key = resolve_bidder_storage_path(
        bidder_organization_id=submission.bidder_organization_id,
        bid_submission_id=submission.id,
        document_id=doc_id,
    )

    file_size_bytes, sha256_hash, page_count = await stream_validate_and_store_bidder_pdf(
        upload_file=file,
        dest_path=dest_path,
    )

    existing_dup = (
        await db.execute(
            select(BidderDocument).where(
                BidderDocument.bid_submission_id == submission.id,
                BidderDocument.sha256_hash == sha256_hash,
            )
        )
    ).scalar_one_or_none()
    if existing_dup:
        cleanup_stored_file(dest_path)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A document with identical SHA-256 checksum already exists in this submission.",
        )

    # P2-4: Uploading a new document invalidates prior READY_FOR_ASSESSMENT readiness
    if submission.status == "READY_FOR_ASSESSMENT":
        submission.status = "SUBMITTED"

    doc = BidderDocument(
        id=doc_id,
        bid_submission_id=submission.id,
        bidder_organization_id=submission.bidder_organization_id,
        original_filename=safe_filename,
        storage_key=rel_key,
        sha256_hash=sha256_hash,
        file_size_bytes=file_size_bytes,
        mime_type="application/pdf",
        document_category=cat_clean,
        processing_status="UPLOADED",
        page_count=page_count,
        uploaded_by_user_id=current_user.id,
    )
    db.add(doc)
    db.add(
        AuditLog(
            organization_id=submission.bidder_organization_id,
            user_id=current_user.id,
            action="BIDDER_DOCUMENT_UPLOADED",
            target_type="BidderDocument",
            target_id=str(doc.id),
            diff_json={
                "bid_submission_id": str(submission.id),
                "document_category": cat_clean,
                "sha256_hash": sha256_hash,
                "page_count": page_count,
            },
        )
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        cleanup_stored_file(dest_path)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A document with identical SHA-256 checksum already exists in this submission.",
        )
    except Exception:
        await db.rollback()
        cleanup_stored_file(dest_path)
        raise
    await db.refresh(doc)
    return doc


async def enqueue_bidder_document_processing(
    submission_id: UUID,
    document_id: UUID,
    current_user: User,
    db: AsyncSession,
) -> TenderProcessingJob:
    submission = await get_authorized_submission(
        submission_id, current_user, db, require_bidder_owner=True
    )
    if submission.status in ("WITHDRAWN", "SUPERSEDED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot process documents for a '{submission.status}' submission.",
        )

    doc = (
        await db.execute(
            select(BidderDocument).where(
                BidderDocument.id == document_id,
                BidderDocument.bid_submission_id == submission.id,
            )
        )
    ).scalar_one_or_none()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bidder document not found.",
        )

    idem_key = f"BIDDER_PAGE_EXTRACTION:{document_id}"
    active_job = (
        await db.execute(
            select(TenderProcessingJob)
            .where(
                TenderProcessingJob.bidder_document_id == document_id,
                TenderProcessingJob.idempotency_key == idem_key,
                TenderProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
            )
            .order_by(TenderProcessingJob.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if active_job:
        worker_manager.notify()
        return active_job

    job = TenderProcessingJob(
        tender_id=submission.tender_id,
        tender_document_id=None,
        bid_submission_id=submission.id,
        bidder_document_id=document_id,
        job_type="BIDDER_PAGE_EXTRACTION",
        status="QUEUED",
        idempotency_key=idem_key,
        retry_count=0,
        max_retries=settings.JOB_DEFAULT_MAX_RETRIES,
        progress_pct=0,
        current_stage="QUEUED",
    )
    doc.processing_status = "QUEUED"
    if submission.status == "DRAFT":
        submission.status = "SUBMITTED"
        submission.submitted_at = submission.submitted_at or datetime.now(timezone.utc)
    db.add(job)
    db.add(
        AuditLog(
            organization_id=submission.bidder_organization_id,
            user_id=current_user.id,
            action="BIDDER_DOCUMENT_PROCESSING_ENQUEUED",
            target_type="TenderProcessingJob",
            target_id=str(document_id),
            diff_json={"bid_submission_id": str(submission.id), "job_type": "BIDDER_PAGE_EXTRACTION"},
        )
    )
    await db.commit()
    await db.refresh(job)
    worker_manager.notify()
    return job


async def get_bidder_document_pages(
    submission_id: UUID,
    document_id: UUID,
    current_user: User,
    db: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[int, List[BidderDocumentPage]]:
    submission = await get_authorized_submission(submission_id, current_user, db)
    doc = (
        await db.execute(
            select(BidderDocument).where(
                BidderDocument.id == document_id,
                BidderDocument.bid_submission_id == submission.id,
            )
        )
    ).scalar_one_or_none()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bidder document not found.",
        )

    total = (
        await db.execute(
            select(func.count(BidderDocumentPage.id)).where(
                BidderDocumentPage.bidder_document_id == document_id
            )
        )
    ).scalar() or 0
    pages = list(
        (
            await db.execute(
                select(BidderDocumentPage)
                .where(BidderDocumentPage.bidder_document_id == document_id)
                .order_by(BidderDocumentPage.page_number.asc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return int(total), pages


async def enqueue_bidder_evidence_extraction(
    submission_id: UUID,
    document_id: UUID,
    current_user: User,
    db: AsyncSession,
) -> TenderProcessingJob:
    """Enqueue async BIDDER_EVIDENCE_EXTRACTION for a READY BidderDocument (owning bidder only)."""
    submission = await get_authorized_submission(
        submission_id, current_user, db, require_bidder_owner=True
    )
    if submission.status in ("WITHDRAWN", "SUPERSEDED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot extract evidence for a '{submission.status}' submission.",
        )

    doc = (
        await db.execute(
            select(BidderDocument).where(
                BidderDocument.id == document_id,
                BidderDocument.bid_submission_id == submission.id,
            )
        )
    ).scalar_one_or_none()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bidder document not found.",
        )

    if doc.processing_status != "READY":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document page extraction must complete (status READY) before extracting evidence.",
        )

    idem_key = f"BIDDER_EVIDENCE_EXTRACTION:{document_id}:{doc.sha256_hash}"
    active_job = (
        await db.execute(
            select(TenderProcessingJob)
            .where(
                TenderProcessingJob.bidder_document_id == document_id,
                TenderProcessingJob.idempotency_key == idem_key,
                TenderProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
            )
            .order_by(TenderProcessingJob.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if active_job:
        worker_manager.notify()
        return active_job

    job = TenderProcessingJob(
        tender_id=submission.tender_id,
        tender_document_id=None,
        bid_submission_id=submission.id,
        bidder_document_id=document_id,
        job_type="BIDDER_EVIDENCE_EXTRACTION",
        status="QUEUED",
        idempotency_key=idem_key,
        retry_count=0,
        max_retries=settings.JOB_DEFAULT_MAX_RETRIES,
        progress_pct=0,
        current_stage="QUEUED",
    )
    db.add(job)
    db.add(
        AuditLog(
            organization_id=submission.bidder_organization_id,
            user_id=current_user.id,
            action="BIDDER_EVIDENCE_EXTRACTION_ENQUEUED",
            target_type="TenderProcessingJob",
            target_id=str(document_id),
            diff_json={
                "bid_submission_id": str(submission.id),
                "job_type": "BIDDER_EVIDENCE_EXTRACTION",
                "sha256_hash": doc.sha256_hash,
            },
        )
    )
    await db.commit()
    await db.refresh(job)
    worker_manager.notify()
    return job


async def list_submission_extracted_evidence(
    submission_id: UUID,
    current_user: User,
    db: AsyncSession,
    *,
    document_id: Optional[UUID] = None,
    evidence_type: Optional[str] = None,
    extraction_status: Optional[str] = None,
    include_superseded: bool = False,
) -> List[BidderExtractedEvidence]:
    """List extracted evidence claims for an authorized submission (owning bidder or procuring org)."""
    submission = await get_authorized_submission(submission_id, current_user, db)
    stmt = (
        select(BidderExtractedEvidence)
        .where(BidderExtractedEvidence.bid_submission_id == submission.id)
        .order_by(
            BidderExtractedEvidence.source_page_number.asc(),
            BidderExtractedEvidence.created_at.asc(),
        )
    )
    if not include_superseded:
        stmt = stmt.where(BidderExtractedEvidence.is_superseded.is_(False))
    if document_id is not None:
        stmt = stmt.where(BidderExtractedEvidence.bidder_document_id == document_id)
    if evidence_type:
        stmt = stmt.where(BidderExtractedEvidence.evidence_type == evidence_type.strip().upper())
    if extraction_status:
        stmt = stmt.where(BidderExtractedEvidence.extraction_status == extraction_status.strip().upper())

    return list((await db.execute(stmt)).scalars().all())


async def persist_submission_mappings(
    submission_id: UUID,
    db: AsyncSession,
    *,
    mapper: Optional[Any] = None,
) -> Tuple[List[RequirementEvidenceLink], bool]:
    """Compute and idempotently persist RequirementEvidenceLink rows for a BidSubmission."""
    from app.services.requirement_evidence_mapper import RequirementEvidenceMapper

    submission = (
        await db.execute(select(BidSubmission).where(BidSubmission.id == submission_id))
    ).scalar_one_or_none()
    if not submission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bid submission not found.")

    requirements = list(
        (
            await db.execute(
                select(TenderRequirement)
                .where(
                    TenderRequirement.tender_id == submission.tender_id,
                    TenderRequirement.review_status != "REJECTED",
                )
                .order_by(TenderRequirement.requirement_code.asc())
            )
        )
        .scalars()
        .all()
    )
    evidences = list(
        (
            await db.execute(
                select(BidderExtractedEvidence)
                .where(
                    BidderExtractedEvidence.bid_submission_id == submission.id,
                    BidderExtractedEvidence.is_superseded.is_(False),
                )
                .order_by(BidderExtractedEvidence.source_page_number.asc())
            )
        )
        .scalars()
        .all()
    )

    active_links = list(
        (
            await db.execute(
                select(RequirementEvidenceLink).where(
                    RequirementEvidenceLink.bid_submission_id == submission.id,
                    RequirementEvidenceLink.is_superseded.is_(False),
                )
            )
        )
        .scalars()
        .all()
    )
    max_ver = (
        await db.execute(
            select(func.max(RequirementEvidenceLink.mapping_version)).where(
                RequirementEvidenceLink.bid_submission_id == submission.id
            )
        )
    ).scalar()
    next_ver = int(max_ver or 0) + 1

    confirmed_pairs = {
        (lnk.tender_requirement_id, lnk.bidder_extracted_evidence_id)
        for lnk in active_links
        if lnk.is_human_confirmed
    }
    valid_ev_ids = {ev.id for ev in evidences}
    for lnk in active_links:
        if lnk.is_human_confirmed:
            if lnk.bidder_extracted_evidence_id and lnk.bidder_extracted_evidence_id not in valid_ev_ids:
                lnk.is_superseded = True
                lnk.is_stale = True
                lnk.invalidation_reason = "Source evidence was superseded."
        else:
            lnk.is_superseded = True
    await db.flush()

    active_mapper = mapper or RequirementEvidenceMapper()
    payloads, semantic_fallback_used = await active_mapper.compute_mappings(
        requirements=requirements,
        evidences=evidences,
    )

    created_links: List[RequirementEvidenceLink] = []
    for p in payloads:
        pair = (p["tender_requirement_id"], p["bidder_extracted_evidence_id"])
        if pair in confirmed_pairs:
            continue
        link = RequirementEvidenceLink(
            bid_submission_id=submission.id,
            bidder_organization_id=submission.bidder_organization_id,
            mapping_version=next_ver,
            **p,
        )
        db.add(link)
        created_links.append(link)

    await db.commit()
    return created_links, semantic_fallback_used


async def enqueue_submission_evidence_mapping(
    submission_id: UUID,
    current_user: User,
    db: AsyncSession,
    *,
    recalculate: bool = False,
) -> TenderProcessingJob:
    """Enqueue async BIDDER_EVIDENCE_MAPPING job for a BidSubmission."""
    submission = await get_authorized_submission(submission_id, current_user, db)
    if submission.status in ("WITHDRAWN", "SUPERSEDED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot map evidence for a '{submission.status}' submission.",
        )

    docs = list(submission.documents or [])
    if not docs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Upload at least one bidder document before mapping evidence.",
        )
    anchor_doc_id = docs[-1].id
    idem_key = f"BIDDER_EVIDENCE_MAPPING:{submission.id}"

    if not recalculate:
        active_job = (
            await db.execute(
                select(TenderProcessingJob)
                .where(
                    TenderProcessingJob.bid_submission_id == submission.id,
                    TenderProcessingJob.idempotency_key == idem_key,
                    TenderProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
                )
                .order_by(TenderProcessingJob.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if active_job:
            worker_manager.notify()
            return active_job

    job = TenderProcessingJob(
        tender_id=submission.tender_id,
        tender_document_id=None,
        bid_submission_id=submission.id,
        bidder_document_id=anchor_doc_id,
        job_type="BIDDER_EVIDENCE_MAPPING",
        status="QUEUED",
        idempotency_key=f"{idem_key}:{uuid4().hex[:8]}" if recalculate else idem_key,
        retry_count=0,
        max_retries=settings.JOB_DEFAULT_MAX_RETRIES,
        progress_pct=0,
        current_stage="QUEUED",
    )
    db.add(job)
    db.add(
        AuditLog(
            organization_id=current_user.organization_id or submission.bidder_organization_id,
            user_id=current_user.id,
            action="BIDDER_EVIDENCE_MAPPING_ENQUEUED",
            target_type="TenderProcessingJob",
            target_id=str(submission.id),
            diff_json={"bid_submission_id": str(submission.id), "recalculate": recalculate},
        )
    )
    await db.commit()
    await db.refresh(job)
    worker_manager.notify()
    return job


async def get_submission_mappings_overview(
    submission_id: UUID,
    current_user: User,
    db: AsyncSession,
    *,
    requirement_id: Optional[UUID] = None,
) -> dict:
    """Retrieve requirement-to-evidence mappings with live staleness/invalidation detection."""
    submission = await get_authorized_submission(submission_id, current_user, db)

    req_stmt = (
        select(TenderRequirement)
        .where(
            TenderRequirement.tender_id == submission.tender_id,
            TenderRequirement.review_status != "REJECTED",
        )
        .order_by(TenderRequirement.requirement_code.asc())
    )
    if requirement_id is not None:
        req_stmt = req_stmt.where(TenderRequirement.id == requirement_id)
    requirements = list((await db.execute(req_stmt)).scalars().all())
    if requirement_id is not None and not requirements:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tender requirement not found.")

    evidences = list(
        (
            await db.execute(
                select(BidderExtractedEvidence).where(
                    BidderExtractedEvidence.bid_submission_id == submission.id,
                    BidderExtractedEvidence.is_superseded.is_(False),
                )
            )
        )
        .scalars()
        .all()
    )
    valid_ev_ids = {ev.id for ev in evidences}

    links = list(
        (
            await db.execute(
                select(RequirementEvidenceLink)
                .where(
                    RequirementEvidenceLink.bid_submission_id == submission.id,
                    RequirementEvidenceLink.is_superseded.is_(False),
                )
                .order_by(RequirementEvidenceLink.relevance_score.desc())
            )
        )
        .scalars()
        .all()
    )

    req_by_id = {r.id: r for r in requirements}
    stale_changed = False
    for lnk in links:
        if lnk.bidder_extracted_evidence_id and lnk.bidder_extracted_evidence_id not in valid_ev_ids:
            if not lnk.is_stale or not lnk.is_superseded:
                lnk.is_stale = True
                lnk.is_superseded = True
                lnk.invalidation_reason = "Source evidence was superseded."
                stale_changed = True
        elif lnk.tender_requirement_id in req_by_id and lnk.requirement_updated_at_snapshot is not None:
            req_obj = req_by_id[lnk.tender_requirement_id]
            if req_obj.updated_at and req_obj.updated_at != lnk.requirement_updated_at_snapshot:
                if not lnk.is_stale:
                    lnk.is_stale = True
                    lnk.invalidation_reason = "Tender requirement was modified after mapping."
                    stale_changed = True
    if stale_changed:
        await db.commit()

    active_links = [lnk for lnk in links if not lnk.is_superseded]
    links_by_req: dict = {}
    matched_ev_ids = set()
    semantic_fallback_used = False
    for lnk in active_links:
        links_by_req.setdefault(lnk.tender_requirement_id, []).append(lnk)
        if lnk.bidder_extracted_evidence_id and lnk.mapping_status != "UNMATCHED":
            matched_ev_ids.add(lnk.bidder_extracted_evidence_id)
        if "deterministic keyword fallback" in (lnk.matching_rationale or ""):
            semantic_fallback_used = True

    def _overall_status(req_links: List[RequirementEvidenceLink]) -> str:
        statuses = {l.mapping_status for l in req_links}
        if not req_links or statuses == {"UNMATCHED"}:
            return "UNMATCHED"
        if "CONFLICTING" in statuses:
            return "CONFLICTING"
        if "NEEDS_REVIEW" in statuses:
            return "NEEDS_REVIEW"
        if "MATCHED" in statuses:
            return "MATCHED"
        if "POTENTIAL_MATCH" in statuses:
            return "POTENTIAL_MATCH"
        return "UNMATCHED"

    groups = []
    unmatched_requirements = []
    counts = {"MATCHED": 0, "POTENTIAL_MATCH": 0, "UNMATCHED": 0, "NEEDS_REVIEW": 0, "CONFLICTING": 0}
    for req in requirements:
        req_links = links_by_req.get(req.id, [])
        overall = _overall_status(req_links)
        counts[overall] = counts.get(overall, 0) + 1
        grp = {
            "tender_requirement_id": req.id,
            "requirement_code": req.requirement_code,
            "primary_category": req.primary_category,
            "requirement_type": req.requirement_type,
            "normalized_statement": req.normalized_statement,
            "expected_document_or_evidence": req.expected_document_or_evidence,
            "overall_mapping_status": overall,
            "is_stale": any(l.is_stale for l in req_links),
            "links": req_links,
        }
        groups.append(grp)
        if overall == "UNMATCHED":
            unmatched_requirements.append(grp)

    unmatched_evidences = [
        ev
        for ev in evidences
        if ev.id not in matched_ev_ids and ev.extraction_status in ("EXTRACTED", "LOW_CONFIDENCE")
    ]

    return {
        "bid_submission_id": submission.id,
        "tender_id": submission.tender_id,
        "total_requirements": len(requirements),
        "matched_count": counts["MATCHED"],
        "potential_match_count": counts["POTENTIAL_MATCH"],
        "unmatched_requirement_count": counts["UNMATCHED"],
        "conflicting_count": counts["CONFLICTING"],
        "needs_review_count": counts["NEEDS_REVIEW"],
        "unmatched_evidence_count": len(unmatched_evidences),
        "semantic_fallback_used": semantic_fallback_used,
        "groups": groups,
        "unmatched_requirements": unmatched_requirements,
        "unmatched_evidences": unmatched_evidences,
    }
