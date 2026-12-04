# BidGuard Compliance — Domain Model

## 1. Conceptual Entity-Relationship Diagram

```mermaid
erDiagram
    ORGANIZATION ||--o{ BID_SUBMISSION : "submits (bidder_org)"
    TENDER ||--o{ BID_SUBMISSION : "receives"
    BID_SUBMISSION ||--o{ BIDDER_DOCUMENT : "contains"
    BIDDER_DOCUMENT ||--o{ BIDDER_DOCUMENT_PAGE : "has pages"
    BIDDER_DOCUMENT ||--o{ BIDDER_EXTRACTED_EVIDENCE : "yields"
    TENDER_REQUIREMENT ||--o{ TENDER_REQUIREMENT_EVIDENCE : "expects"
    BIDDER_EXTRACTED_EVIDENCE }o--o{ TENDER_REQUIREMENT : "linked via RequirementEvidenceLink"
    BID_SUBMISSION ||--o{ COMPLIANCE_ASSESSMENT : "evaluated in"
    TENDER_REQUIREMENT ||--o{ COMPLIANCE_ASSESSMENT : "assessed against"
    COMPLIANCE_ASSESSMENT ||--o{ COMPLIANCE_ASSESSMENT_VERSION : "versioned snapshots"
    COMPLIANCE_ASSESSMENT ||--o{ REVIEW_DECISION : "reviewed via"
```

## 2. Core Domain Entities (Proposed Phase 2.1 Additions)

### A. Bidder Organization (Reused `Organization`)
- Reuse existing `organizations` table (`Organization`). One organization can participate in multiple tenders; multiple users (`User` + `UserRole`) within that organization can manage its submissions.
- Consortium / Joint Venture participation is modeled at the **submission** level (later enhancement: `submission_participants` join table) rather than duplicating `organizations`.

### B. `BidSubmission` (`bid_submissions`)
Represents one bidder's participation in one tender (separate from legacy Phase 1 `bidders` table used by Golden Demo):
- `id` (UUID PK), `tender_id` (FK `tenders.id`), `bidder_organization_id` (FK `organizations.id`), `procuring_organization_id` (FK `organizations.id`, denormalized from `tender.organization_id` for fast RLS).
- `submission_reference` (string, unique per tender), `submission_version` (integer, default `1`, supports amendments/resubmissions), `supersedes_submission_id` (nullable self-FK).
- `status`: `DRAFT` | `DOCUMENTS_UPLOADED` | `PROCESSING` | `READY_FOR_EVALUATION` | `EVALUATED` | `UNDER_REVIEW` | `FINALIZED` | `WITHDRAWN`.
- `evaluation_state`, `review_state`, `created_by_user_id`, timestamps.

### C. `BidderDocument` (`bidder_documents`)
Represents a PDF uploaded for a `BidSubmission`:
- `id`, `bid_submission_id` (FK), `bidder_organization_id`, `original_filename`, `storage_path`, `file_size_bytes`, `sha256_hash`, `total_pages`.
- `document_category` (configurable taxonomy, e.g., `COMPANY_REGISTRATION`, `GST_CERTIFICATE`, `PAN_CARD`, `UDYAM_MSME`, `FINANCIAL_STATEMENT`, `TURNOVER_CERTIFICATE`, `CA_CERTIFICATE`, `EXPERIENCE_CERTIFICATE`, `PURCHASE_ORDER`, `WORK_COMPLETION`, `TECHNICAL_SPEC_SHEET`, `OEM_AUTHORIZATION`, `BANK_SOLVENCY`, `EMD_PROOF`, `POWER_OF_ATTORNEY`, `DECLARATION`, `OTHER`).
- `processing_status`: `UPLOADED` | `QUEUED` | `PROCESSING` | `READY` | `FAILED`.

### D. `BidderDocumentPage` (`bidder_document_pages`)
Mirrors `TenderDocumentPage`: `bidder_document_id`, `page_number`, `extracted_text`, `extraction_method`, `extraction_status`, `ocr_confidence`.

### E. `BidderExtractedEvidence` (`bidder_extracted_evidences`)
Typed, source-grounded claim extracted from a `BidderDocument`:
- `id`, `bid_submission_id`, `bidder_document_id`, `source_page_number`, `source_text`, `source_quote_verified` (bool), `source_document_sha256`.
- `evidence_type` (aligned with `TenderRequirementEvidence.evidence_type` where applicable), `structured_payload` (JSONB: normalized numbers, currency, dates, entity names, identifiers), `valid_from`, `valid_until`, `issuing_authority`.
- `extraction_confidence`, `verification_status` (`UNVERIFIED` | `CONSISTENCY_CHECKED` | `EXTERNALLY_VERIFIED` | `FAILED_VERIFICATION`), `review_status` (`DRAFT` | `CONFIRMED` | `REJECTED` | `NEEDS_REVIEW`).

### F. `RequirementEvidenceLink` (`requirement_evidence_links`)
Many-to-many association between `TenderRequirement` (and optional `TenderRequirementEvidence`) and `BidderExtractedEvidence`:
- `id`, `bid_submission_id`, `tender_requirement_id`, `expected_evidence_id` (nullable FK `tender_requirement_evidence.id`), `extracted_evidence_id` (FK `bidder_extracted_evidences.id`).
- `link_source`: `DETERMINISTIC_RULE` | `AI_CANDIDATE` | `HUMAN_MAPPED`.
- `mapping_status`: `SUGGESTED` | `CONFIRMED` | `REJECTED` | `NEEDS_REVIEW`.
- `relevance_score`, `rationale`.

### G. `ComplianceAssessment` (`compliance_assessments`) & `ComplianceAssessmentSnapshot` (`compliance_assessment_snapshots`)
One row per `(bid_submission_id, tender_requirement_id)` representing current assessment + immutable versioned snapshots:
- **Independent Dimension States (never collapsed into one opaque percentage):**
  1. `availability_status`: `PRESENT` | `PARTIAL` | `MISSING`
  2. `relevance_status`: `MATCHED` | `AMBIGUOUS` | `UNMATCHED`
  3. `completeness_status`: `COMPLETE` | `INCOMPLETE`
  4. `validity_status`: `VALID_IN_WINDOW` | `EXPIRED` | `NOT_YET_VALID` | `UNDETERMINED`
  5. `authenticity_status`: `UNVERIFIED_DOCUMENT` | `CONSISTENCY_VERIFIED` | `EXTERNAL_VERIFIED` | `EXTERNAL_MISMATCH`
  6. `requirement_satisfaction_status`: `COMPLIANT` | `NON_COMPLIANT` | `PARTIALLY_COMPLIANT` | `INSUFFICIENT_EVIDENCE` | `NOT_SUBMITTED` | `NEEDS_REVIEW` | `NOT_APPLICABLE`
  7. `human_review_status`: `PENDING_REVIEW` | `CONFIRMED` | `OVERRIDDEN` | `CLARIFICATION_REQUESTED`
- **Traceability:** `rule_id`, `rule_version`, `explanation`, `missing_items_json`, `contradictions_json`, `assessment_version`, `review_version`, `is_stale` (bool, triggered on source/requirement/rule change).
