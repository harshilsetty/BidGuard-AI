# BidGuard Compliance — Proposed API Contract (Phase 2.1)

> **Note:** Specification only. No endpoints are implemented in Phase 2.1A. All routes sit under `/api/v1` and follow existing Pydantic v2 + `get_authorized_*` tenant checks.

## 1. Bid Submissions
- `POST /api/v1/tenders/{tender_id}/submissions` — Create a `BidSubmission` (supports `submission_version`, `supersedes_submission_id`).
- `GET /api/v1/tenders/{tender_id}/submissions` — List submissions visible to the caller (all for procuring org; own org's submissions for `BIDDER`).
- `GET /api/v1/submissions/{submission_id}` — Retrieve submission detail, document counts, and assessment summary.

## 2. Bidder Documents & Async Processing
- `POST /api/v1/submissions/{submission_id}/documents` — Multipart PDF upload (`document_category`), SHA-256 deduplication, stores tenant-scoped PDF.
- `GET /api/v1/submissions/{submission_id}/documents` — List uploaded bidder documents and `processing_status`.
- `POST /api/v1/submissions/{submission_id}/documents/{document_id}/process` (`202 Accepted`) — Enqueue `BIDDER_PAGE_EXTRACTION` job.
- `POST /api/v1/submissions/{submission_id}/documents/{document_id}/extract-evidence` (`202 Accepted`) — Enqueue `BIDDER_EVIDENCE_EXTRACTION` job.
- `GET /api/v1/submissions/{submission_id}/jobs/{job_id}` — Poll job status, progress, and sanitized errors.
- `GET /api/v1/submissions/{submission_id}/documents/{document_id}/pages` — Retrieve extracted pages for source-quote inspection.

## 3. Extracted Evidence & Requirement Linking
- `GET /api/v1/submissions/{submission_id}/evidence` — List normalized `BidderExtractedEvidence` items (filterable by `evidence_type`, `review_status`, `verification_status`).
- `POST /api/v1/submissions/{submission_id}/evidence-links` — Create or update `RequirementEvidenceLink` (`tender_requirement_id`, `extracted_evidence_id`, `expected_evidence_id`).
- `GET /api/v1/submissions/{submission_id}/evidence-links` — List all requirement-to-evidence links.

## 4. Compliance Assessment & Versioned History
- `POST /api/v1/submissions/{submission_id}/evaluate` — Execute deterministic evaluation engine (`COMPLIANCE_EVALUATION`), producing/updating `ComplianceAssessment` rows and creating an immutable `ComplianceAssessmentSnapshot`.
- `GET /api/v1/submissions/{submission_id}/assessments` — List requirement-level assessments with all 7 independent dimension statuses, `rule_id`, `rule_version`, `explanation`, `missing_items`, `contradictions`, and `is_stale` flag.
- `GET /api/v1/submissions/{submission_id}/assessments/{assessment_id}/history` — List immutable assessment snapshots.

## 5. Human Review Integration
- `GET /api/v1/submissions/{submission_id}/review-queue` — Filterable queue of `NEEDS_REVIEW`, `INSUFFICIENT_EVIDENCE`, `PARTIALLY_COMPLIANT`, and `is_stale` items.
- `POST /api/v1/submissions/{submission_id}/review-decisions` — Record append-only `ReviewDecision` (`review_version` optimistic concurrency) for `COMPLIANCE_ASSESSMENT`, `EXTRACTED_EVIDENCE`, or `EVIDENCE_LINK`.
