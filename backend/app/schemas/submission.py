from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BidSubmissionCreateRequest(BaseModel):
    tender_id: UUID
    supersedes_submission_id: Optional[UUID] = None
    submission_reference: Optional[str] = Field(default=None, max_length=64)


class BidSubmissionLifecycleResponse(BaseModel):
    id: UUID
    tender_id: UUID
    status: str
    submission_version: int
    submitted_at: Optional[datetime] = None
    withdrawn_at: Optional[datetime] = None
    superseded_at: Optional[datetime] = None
    updated_at: datetime


class BidderDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    bid_submission_id: UUID
    bidder_organization_id: UUID
    original_filename: str
    sha256_hash: str
    file_size_bytes: int
    mime_type: str
    document_category: str
    processing_status: str
    page_count: int
    uploaded_by_user_id: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime


class BidSubmissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tender_id: UUID
    bidder_organization_id: UUID
    procuring_organization_id: UUID
    submission_reference: str
    submission_version: int
    supersedes_submission_id: Optional[UUID] = None
    status: str
    created_by_user_id: Optional[UUID] = None
    submitted_at: Optional[datetime] = None
    withdrawn_at: Optional[datetime] = None
    superseded_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    document_count: int = 0
    documents: List[BidderDocumentResponse] = Field(default_factory=list)


class BidderDocumentPageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    bidder_document_id: UUID
    page_number: int
    extracted_text: str
    extraction_method: str
    extraction_status: str
    ocr_confidence: Optional[float] = None
    created_at: datetime


class BidderDocumentPagesListResponse(BaseModel):
    bidder_document_id: UUID
    total: int
    limit: int
    offset: int
    items: List[BidderDocumentPageResponse]


class TenderPublishRequest(BaseModel):
    is_published_for_bidding: bool = True
    submission_window_start: Optional[datetime] = None
    submission_window_end: Optional[datetime] = None
    eligible_bidder_org_ids: Optional[List[UUID]] = None


class PublishedTenderSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    gem_tender_id: Optional[str] = None
    procuring_organization_id: Optional[UUID] = None
    is_published_for_bidding: bool
    published_at: Optional[datetime] = None
    submission_window_start: Optional[datetime] = None
    submission_window_end: Optional[datetime] = None


class BidderExtractedEvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    bid_submission_id: UUID
    bidder_document_id: UUID
    bidder_organization_id: UUID
    source_page_number: int
    evidence_type: str
    claim_summary: str
    extracted_value_json: dict
    source_text: str
    source_quote_verified: bool
    source_document_sha256: str
    confidence: float
    extraction_status: str
    extraction_method: str
    model_provider: Optional[str] = None
    model_version: Optional[str] = None
    extraction_version: int
    is_superseded: bool
    failure_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class RequirementEvidenceLinkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    bid_submission_id: UUID
    tender_requirement_id: UUID
    bidder_extracted_evidence_id: Optional[UUID] = None
    bidder_organization_id: UUID
    mapping_method: str
    relevance_score: float
    mapping_status: str
    is_human_confirmed: bool
    matching_rationale: str
    source_document_id: Optional[UUID] = None
    source_page_number: Optional[int] = None
    source_quote: Optional[str] = None
    source_quote_verified: bool
    mapping_version: int
    is_superseded: bool
    is_stale: bool
    invalidation_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class RequirementMappingGroupResponse(BaseModel):
    tender_requirement_id: UUID
    requirement_code: str
    primary_category: str
    requirement_type: str
    normalized_statement: str
    expected_document_or_evidence: Optional[str] = None
    overall_mapping_status: str
    is_stale: bool
    links: List[RequirementEvidenceLinkResponse] = Field(default_factory=list)


class SubmissionMappingsOverviewResponse(BaseModel):
    bid_submission_id: UUID
    tender_id: UUID
    total_requirements: int
    matched_count: int
    potential_match_count: int
    unmatched_requirement_count: int
    conflicting_count: int
    needs_review_count: int
    unmatched_evidence_count: int
    semantic_fallback_used: bool = False
    groups: List[RequirementMappingGroupResponse] = Field(default_factory=list)
    unmatched_requirements: List[RequirementMappingGroupResponse] = Field(default_factory=list)
    unmatched_evidences: List[BidderExtractedEvidenceResponse] = Field(default_factory=list)
