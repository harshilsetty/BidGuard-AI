from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user, get_db, require_permission
from app.models.submission import BidSubmission, BidderDocument
from app.models.tender import TenderProcessingJob
from app.models.user import User
from app.schemas.submission import (
    BidSubmissionCreateRequest,
    BidSubmissionLifecycleResponse,
    BidSubmissionResponse,
    BidderDocumentPageResponse,
    BidderDocumentPagesListResponse,
    BidderDocumentResponse,
    BidderExtractedEvidenceResponse,
    PublishedTenderSummaryResponse,
    RequirementEvidenceLinkResponse,
    RequirementMappingGroupResponse,
    SubmissionMappingsOverviewResponse,
    TenderPublishRequest,
)
from app.schemas.tender import TenderProcessingJobResponse
from app.services.submission_service import (
    create_bid_submission,
    enqueue_bidder_document_processing,
    enqueue_bidder_evidence_extraction,
    enqueue_submission_evidence_mapping,
    get_authorized_submission,
    get_bidder_document_pages,
    get_submission_mappings_overview,
    list_accessible_submissions,
    list_eligible_published_tenders,
    list_submission_extracted_evidence,
    publish_tender_for_bidding,
    upload_bidder_document,
    withdraw_bid_submission,
)

router = APIRouter(tags=["BidGuard Compliance - Submissions"])


def _to_submission_response(sub: BidSubmission) -> BidSubmissionResponse:
    docs = [BidderDocumentResponse.model_validate(d) for d in (sub.documents or [])]
    return BidSubmissionResponse(
        id=sub.id,
        tender_id=sub.tender_id,
        bidder_organization_id=sub.bidder_organization_id,
        procuring_organization_id=sub.procuring_organization_id,
        submission_reference=sub.submission_reference,
        submission_version=sub.submission_version,
        supersedes_submission_id=sub.supersedes_submission_id,
        status=sub.status,
        created_by_user_id=sub.created_by_user_id,
        submitted_at=sub.submitted_at,
        withdrawn_at=sub.withdrawn_at,
        superseded_at=sub.superseded_at,
        created_at=sub.created_at,
        updated_at=sub.updated_at,
        document_count=len(docs),
        documents=docs,
    )


@router.post(
    "/tenders/{tender_id}/publish",
    response_model=PublishedTenderSummaryResponse,
)
async def publish_tender_endpoint(
    tender_id: UUID,
    payload: TenderPublishRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("tender:update")),
):
    tender, pub = await publish_tender_for_bidding(
        tender_id=tender_id,
        current_user=current_user,
        db=db,
        is_published=payload.is_published_for_bidding,
        submission_window_start=payload.submission_window_start,
        submission_window_end=payload.submission_window_end,
        eligible_bidder_org_ids=payload.eligible_bidder_org_ids,
    )
    return PublishedTenderSummaryResponse(
        id=tender.id,
        title=tender.title,
        gem_tender_id=tender.gem_tender_id,
        procuring_organization_id=tender.organization_id,
        is_published_for_bidding=pub.is_published_for_bidding,
        published_at=pub.published_at,
        submission_window_start=pub.submission_window_start,
        submission_window_end=pub.submission_window_end,
    )


@router.get(
    "/submissions/eligible-tenders",
    response_model=List[PublishedTenderSummaryResponse],
)
async def list_eligible_tenders_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    rows = await list_eligible_published_tenders(current_user, db)
    return [
        PublishedTenderSummaryResponse(
            id=t.id,
            title=t.title,
            gem_tender_id=t.gem_tender_id,
            procuring_organization_id=t.organization_id,
            is_published_for_bidding=p.is_published_for_bidding,
            published_at=p.published_at,
            submission_window_start=p.submission_window_start,
            submission_window_end=p.submission_window_end,
        )
        for t, p in rows
    ]


@router.post(
    "/tenders/{tender_id}/submissions",
    response_model=BidSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_submission_for_tender(
    tender_id: UUID,
    payload: BidSubmissionCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:create")),
):
    if payload.tender_id != tender_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path tender_id does not match request body tender_id.",
        )
    sub = await create_bid_submission(
        tender_id=tender_id,
        current_user=current_user,
        db=db,
        supersedes_submission_id=payload.supersedes_submission_id,
        submission_reference=payload.submission_reference,
    )
    return _to_submission_response(sub)


@router.get(
    "/tenders/{tender_id}/submissions",
    response_model=List[BidSubmissionResponse],
)
async def list_tender_submissions(
    tender_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    subs = await list_accessible_submissions(current_user, db, tender_id=tender_id)
    return [_to_submission_response(s) for s in subs]


@router.get(
    "/submissions",
    response_model=List[BidSubmissionResponse],
)
async def list_all_accessible_submissions(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    subs = await list_accessible_submissions(current_user, db)
    return [_to_submission_response(s) for s in subs]


@router.get(
    "/submissions/{submission_id}",
    response_model=BidSubmissionResponse,
)
async def get_submission_detail(
    submission_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    sub = await get_authorized_submission(submission_id, current_user, db)
    return _to_submission_response(sub)


@router.get(
    "/submissions/{submission_id}/status",
    response_model=BidSubmissionLifecycleResponse,
)
async def get_submission_lifecycle_status(
    submission_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    sub = await get_authorized_submission(submission_id, current_user, db)
    return BidSubmissionLifecycleResponse(
        id=sub.id,
        tender_id=sub.tender_id,
        status=sub.status,
        submission_version=sub.submission_version,
        submitted_at=sub.submitted_at,
        withdrawn_at=sub.withdrawn_at,
        superseded_at=sub.superseded_at,
        updated_at=sub.updated_at,
    )


@router.post(
    "/submissions/{submission_id}/withdraw",
    response_model=BidSubmissionResponse,
)
async def withdraw_submission_endpoint(
    submission_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:withdraw")),
):
    sub = await withdraw_bid_submission(submission_id, current_user, db)
    return _to_submission_response(sub)


@router.post(
    "/submissions/{submission_id}/documents",
    response_model=BidderDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_submission_document(
    submission_id: UUID,
    file: UploadFile = File(...),
    document_category: str = Form("OTHER"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bidder_document:upload")),
):
    doc = await upload_bidder_document(submission_id, file, document_category, current_user, db)
    return BidderDocumentResponse.model_validate(doc)


@router.get(
    "/submissions/{submission_id}/documents",
    response_model=List[BidderDocumentResponse],
)
async def list_submission_documents(
    submission_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bidder_document:read")),
):
    sub = await get_authorized_submission(submission_id, current_user, db)
    return [BidderDocumentResponse.model_validate(d) for d in (sub.documents or [])]


@router.get(
    "/submissions/{submission_id}/documents/{document_id}",
    response_model=BidderDocumentResponse,
)
async def get_submission_document_detail(
    submission_id: UUID,
    document_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bidder_document:read")),
):
    sub = await get_authorized_submission(submission_id, current_user, db)
    doc = (
        await db.execute(
            select(BidderDocument).where(
                BidderDocument.id == document_id,
                BidderDocument.bid_submission_id == sub.id,
            )
        )
    ).scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bidder document not found.")
    return BidderDocumentResponse.model_validate(doc)


@router.post(
    "/submissions/{submission_id}/documents/{document_id}/process",
    response_model=TenderProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def enqueue_submission_document_processing(
    submission_id: UUID,
    document_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bidder_document:upload")),
):
    job = await enqueue_bidder_document_processing(submission_id, document_id, current_user, db)
    return TenderProcessingJobResponse.model_validate(job)


@router.get(
    "/submissions/{submission_id}/jobs/{job_id}",
    response_model=TenderProcessingJobResponse,
)
async def get_submission_job_status(
    submission_id: UUID,
    job_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bidder_document:read")),
):
    sub = await get_authorized_submission(submission_id, current_user, db)
    job = (
        await db.execute(
            select(TenderProcessingJob).where(
                TenderProcessingJob.id == job_id,
                TenderProcessingJob.bid_submission_id == sub.id,
            )
        )
    ).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processing job not found.")
    return TenderProcessingJobResponse.model_validate(job)


@router.get(
    "/submissions/{submission_id}/documents/{document_id}/pages",
    response_model=BidderDocumentPagesListResponse,
)
async def list_submission_document_pages(
    submission_id: UUID,
    document_id: UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bidder_document:read")),
):
    total, pages = await get_bidder_document_pages(
        submission_id, document_id, current_user, db, limit=limit, offset=offset
    )
    return BidderDocumentPagesListResponse(
        bidder_document_id=document_id,
        total=total,
        limit=limit,
        offset=offset,
        items=[BidderDocumentPageResponse.model_validate(p) for p in pages],
    )


@router.post(
    "/submissions/{submission_id}/documents/{document_id}/extract-evidence",
    response_model=TenderProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def enqueue_submission_evidence_extraction(
    submission_id: UUID,
    document_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bidder_document:upload")),
):
    job = await enqueue_bidder_evidence_extraction(submission_id, document_id, current_user, db)
    return TenderProcessingJobResponse.model_validate(job)


@router.get(
    "/submissions/{submission_id}/evidence",
    response_model=List[BidderExtractedEvidenceResponse],
)
async def list_submission_evidence_endpoint(
    submission_id: UUID,
    document_id: Optional[UUID] = Query(default=None),
    evidence_type: Optional[str] = Query(default=None),
    extraction_status: Optional[str] = Query(default=None),
    include_superseded: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bidder_document:read")),
):
    items = await list_submission_extracted_evidence(
        submission_id,
        current_user,
        db,
        document_id=document_id,
        evidence_type=evidence_type,
        extraction_status=extraction_status,
        include_superseded=include_superseded,
    )
    return [BidderExtractedEvidenceResponse.model_validate(item) for item in items]


@router.post(
    "/submissions/{submission_id}/map-evidence",
    response_model=TenderProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def enqueue_submission_mapping_endpoint(
    submission_id: UUID,
    recalculate: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    from app.services.rbac_service import RBACService

    _roles, perm_list = await RBACService.get_user_roles_and_permissions(current_user.id, db)
    perms = set(perm_list)
    if not ({"bidder_document:upload", "evaluation:run"} & perms) and not getattr(current_user, "is_super_admin", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing permission to trigger or recalculate requirement-to-evidence mapping.",
        )
    job = await enqueue_submission_evidence_mapping(
        submission_id, current_user, db, recalculate=recalculate
    )
    return TenderProcessingJobResponse.model_validate(job)


@router.get(
    "/submissions/{submission_id}/mappings",
    response_model=SubmissionMappingsOverviewResponse,
)
async def get_submission_mappings_endpoint(
    submission_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    return await get_submission_mappings_overview(submission_id, current_user, db)


@router.get(
    "/submissions/{submission_id}/mappings/requirements/{requirement_id}",
    response_model=RequirementMappingGroupResponse,
)
async def get_requirement_mapping_candidates_endpoint(
    submission_id: UUID,
    requirement_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    overview = await get_submission_mappings_overview(
        submission_id, current_user, db, requirement_id=requirement_id
    )
    return overview["groups"][0]


@router.get(
    "/submissions/{submission_id}/mappings/unmatched-requirements",
    response_model=List[RequirementMappingGroupResponse],
)
async def list_unmatched_requirements_endpoint(
    submission_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    overview = await get_submission_mappings_overview(submission_id, current_user, db)
    return overview["unmatched_requirements"]


@router.get(
    "/submissions/{submission_id}/mappings/unmatched-evidence",
    response_model=List[BidderExtractedEvidenceResponse],
)
async def list_unmatched_evidence_endpoint(
    submission_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("bid_submission:read")),
):
    overview = await get_submission_mappings_overview(submission_id, current_user, db)
    return overview["unmatched_evidences"]
