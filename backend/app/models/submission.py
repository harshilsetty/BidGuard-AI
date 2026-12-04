from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.core.database import Base
from app.models.base import BaseModelMixin


SUBMISSION_STATUSES = (
    "DRAFT",
    "SUBMITTED",
    "PROCESSING",
    "PROCESSING_FAILED",
    "READY_FOR_ASSESSMENT",
    "WITHDRAWN",
    "SUPERSEDED",
)

BIDDER_DOCUMENT_PROCESSING_STATUSES = (
    "UPLOADED",
    "QUEUED",
    "PROCESSING",
    "READY",
    "FAILED",
)


class BidSubmission(Base, BaseModelMixin):
    """Bidder organization's versioned submission against a procuring organization's tender."""

    __tablename__ = "bid_submissions"
    __table_args__ = (
        UniqueConstraint("tender_id", "submission_reference", name="uq_bid_submission_tender_ref"),
        UniqueConstraint(
            "tender_id",
            "bidder_organization_id",
            "submission_version",
            name="uq_bid_submission_tender_org_version",
        ),
        CheckConstraint("submission_version >= 1", name="ck_bid_submission_version_positive"),
        CheckConstraint(
            "supersedes_submission_id IS NULL OR supersedes_submission_id <> id",
            name="ck_bid_submission_no_self_supersede",
        ),
        Index(
            "uq_bid_submission_active_tender_org",
            "tender_id",
            "bidder_organization_id",
            unique=True,
            postgresql_where=text("status NOT IN ('WITHDRAWN', 'SUPERSEDED')"),
        ),
    )

    tender_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bidder_organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    procuring_organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    submission_reference = Column(String(64), nullable=False)
    submission_version = Column(Integer, default=1, nullable=False)
    supersedes_submission_id = Column(
        UUID(as_uuid=True),
        ForeignKey("bid_submissions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status = Column(String(32), default="DRAFT", nullable=False, index=True)
    created_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    withdrawn_at = Column(DateTime(timezone=True), nullable=True)
    superseded_at = Column(DateTime(timezone=True), nullable=True)

    tender = relationship("Tender")
    bidder_organization = relationship("Organization", foreign_keys=[bidder_organization_id])
    procuring_organization = relationship("Organization", foreign_keys=[procuring_organization_id])
    documents = relationship(
        "BidderDocument",
        back_populates="submission",
        cascade="all, delete-orphan",
        order_by="BidderDocument.created_at",
    )
    processing_jobs = relationship(
        "TenderProcessingJob",
        back_populates="bid_submission",
        cascade="all, delete-orphan",
    )


class BidderDocument(Base, BaseModelMixin):
    """Securely stored bidder PDF document scoped to a BidSubmission."""

    __tablename__ = "bidder_documents"
    __table_args__ = (
        UniqueConstraint("bid_submission_id", "sha256_hash", name="uq_bidder_doc_submission_sha256"),
        UniqueConstraint("id", "bid_submission_id", name="uq_bidder_doc_id_submission"),
        CheckConstraint("file_size_bytes > 0", name="ck_bidder_doc_size_positive"),
        CheckConstraint("page_count >= 0", name="ck_bidder_doc_pages_non_negative"),
    )

    bid_submission_id = Column(
        UUID(as_uuid=True),
        ForeignKey("bid_submissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bidder_organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    original_filename = Column(String(255), nullable=False)
    storage_key = Column(String(500), nullable=False)
    sha256_hash = Column(String(64), nullable=False, index=True)
    file_size_bytes = Column(Integer, nullable=False)
    mime_type = Column(String(100), default="application/pdf", nullable=False)
    document_category = Column(String(64), default="OTHER", nullable=False)
    processing_status = Column(String(32), default="UPLOADED", nullable=False, index=True)
    page_count = Column(Integer, default=0, nullable=False)
    uploaded_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    submission = relationship("BidSubmission", back_populates="documents")
    pages = relationship(
        "BidderDocumentPage",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="BidderDocumentPage.page_number",
    )
    processing_jobs = relationship(
        "TenderProcessingJob",
        back_populates="bidder_document",
        cascade="all, delete-orphan",
    )
    extracted_evidences = relationship(
        "BidderExtractedEvidence",
        back_populates="document",
        foreign_keys="[BidderExtractedEvidence.bidder_document_id]",
        cascade="all, delete-orphan",
        order_by="BidderExtractedEvidence.source_page_number",
    )


class BidderDocumentPage(Base, BaseModelMixin):
    """Idempotent page-level extraction output for a BidderDocument."""

    __tablename__ = "bidder_document_pages"
    __table_args__ = (
        UniqueConstraint("bidder_document_id", "page_number", name="uq_bidder_doc_page_number"),
        CheckConstraint("page_number >= 1", name="ck_bidder_doc_page_number_positive"),
    )

    bidder_document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("bidder_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page_number = Column(Integer, nullable=False)
    extracted_text = Column(Text, default="", nullable=False)
    extraction_method = Column(String(32), default="PYMUPDF", nullable=False)
    extraction_status = Column(String(32), default="SUCCEEDED", nullable=False)
    ocr_confidence = Column(Numeric(4, 3), nullable=True)
    metadata_json = Column(JSON, nullable=True)

    document = relationship("BidderDocument", back_populates="pages")


class TenderPublication(Base, BaseModelMixin):
    """Explicit bidder-facing publication & eligibility state for a Tender (kept separate from tenders for Golden Demo compatibility)."""

    __tablename__ = "tender_publications"

    tender_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenders.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    is_published_for_bidding = Column(Boolean, default=False, nullable=False, index=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    submission_window_start = Column(DateTime(timezone=True), nullable=True)
    submission_window_end = Column(DateTime(timezone=True), nullable=True)
    eligible_bidder_org_ids = Column(JSON, nullable=True)

    tender = relationship("Tender")


EVIDENCE_EXTRACTION_STATUSES = (
    "EXTRACTED",
    "LOW_CONFIDENCE",
    "UNVERIFIED_QUOTE",
    "FAILED",
)


class BidderExtractedEvidence(Base, BaseModelMixin):
    """Source-grounded structured evidence claim extracted from a BidderDocument page."""

    __tablename__ = "bidder_extracted_evidences"
    __table_args__ = (
        CheckConstraint("source_page_number >= 1", name="ck_bidder_evidence_page_positive"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="ck_bidder_evidence_confidence_range"),
        ForeignKeyConstraint(
            ["bidder_document_id", "bid_submission_id"],
            ["bidder_documents.id", "bidder_documents.bid_submission_id"],
            name="fk_bidder_evidence_doc_submission",
            ondelete="CASCADE",
        ),
    )

    bid_submission_id = Column(
        UUID(as_uuid=True),
        ForeignKey("bid_submissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bidder_document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("bidder_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bidder_organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_page_number = Column(Integer, nullable=False)
    evidence_type = Column(String(64), nullable=False, index=True)
    claim_summary = Column(Text, nullable=False)
    extracted_value_json = Column(JSON, default=dict, nullable=False)
    source_text = Column(Text, nullable=False)
    source_quote_verified = Column(Boolean, default=False, nullable=False)
    source_document_sha256 = Column(String(64), nullable=False)
    confidence = Column(Float, default=0.0, nullable=False)
    extraction_status = Column(String(32), default="EXTRACTED", nullable=False, index=True)
    extraction_method = Column(String(32), default="LLM_STRUCTURED", nullable=False)
    model_provider = Column(String(64), nullable=True)
    model_version = Column(String(128), nullable=True)
    extraction_version = Column(Integer, default=1, nullable=False)
    is_superseded = Column(Boolean, default=False, nullable=False, index=True)
    failure_reason = Column(Text, nullable=True)

    document = relationship(
        "BidderDocument",
        back_populates="extracted_evidences",
        foreign_keys=[bidder_document_id],
    )
    submission = relationship("BidSubmission", foreign_keys=[bid_submission_id])


MAPPING_METHODS = ("SEMANTIC", "KEYWORD", "MANUAL")
MAPPING_STATUSES = (
    "MATCHED",
    "POTENTIAL_MATCH",
    "UNMATCHED",
    "NEEDS_REVIEW",
    "CONFLICTING",
)


class RequirementEvidenceLink(Base, BaseModelMixin):
    """Source-grounded mapping between a TenderRequirement and BidderExtractedEvidence for a BidSubmission."""

    __tablename__ = "requirement_evidence_links"
    __table_args__ = (
        CheckConstraint("relevance_score >= 0.0 AND relevance_score <= 1.0", name="ck_req_ev_link_score_range"),
        CheckConstraint("source_page_number IS NULL OR source_page_number >= 1", name="ck_req_ev_link_page_positive"),
        CheckConstraint("mapping_method IN ('SEMANTIC', 'KEYWORD', 'MANUAL')", name="ck_req_ev_link_method"),
        CheckConstraint(
            "mapping_status IN ('MATCHED', 'POTENTIAL_MATCH', 'UNMATCHED', 'NEEDS_REVIEW', 'CONFLICTING')",
            name="ck_req_ev_link_status",
        ),
        Index(
            "uq_req_ev_link_active",
            "bid_submission_id",
            "tender_requirement_id",
            "bidder_extracted_evidence_id",
            unique=True,
            postgresql_where=text("is_superseded = false AND bidder_extracted_evidence_id IS NOT NULL"),
        ),
        Index(
            "uq_req_ev_link_active_unmatched",
            "bid_submission_id",
            "tender_requirement_id",
            unique=True,
            postgresql_where=text("is_superseded = false AND bidder_extracted_evidence_id IS NULL"),
        ),
    )

    bid_submission_id = Column(
        UUID(as_uuid=True),
        ForeignKey("bid_submissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tender_requirement_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tender_requirements.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bidder_extracted_evidence_id = Column(
        UUID(as_uuid=True),
        ForeignKey("bidder_extracted_evidences.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    bidder_organization_id = Column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    mapping_method = Column(String(24), default="KEYWORD", nullable=False)
    relevance_score = Column(Float, default=0.0, nullable=False)
    mapping_status = Column(String(24), default="UNMATCHED", nullable=False, index=True)
    is_human_confirmed = Column(Boolean, default=False, nullable=False)
    matching_rationale = Column(Text, default="", nullable=False)
    source_document_id = Column(
        UUID(as_uuid=True),
        ForeignKey("bidder_documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_page_number = Column(Integer, nullable=True)
    source_quote = Column(Text, nullable=True)
    source_quote_verified = Column(Boolean, default=False, nullable=False)
    requirement_updated_at_snapshot = Column(DateTime(timezone=True), nullable=True)
    mapping_version = Column(Integer, default=1, nullable=False)
    is_superseded = Column(Boolean, default=False, nullable=False, index=True)
    is_stale = Column(Boolean, default=False, nullable=False, index=True)
    invalidation_reason = Column(Text, nullable=True)

    submission = relationship("BidSubmission", foreign_keys=[bid_submission_id])
    requirement = relationship("TenderRequirement", foreign_keys=[tender_requirement_id])
    evidence = relationship("BidderExtractedEvidence", foreign_keys=[bidder_extracted_evidence_id])
