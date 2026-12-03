# Tender Readiness Calculation Rules (`rules_version = "2.0G.1"`)

## Dimension 1 — Extraction Completeness
- **Denominator:** `expected_pages = SUM(COALESCE(TenderDocument.total_pages, 0))` (falls back to `total_documents` only if `expected_pages == 0`).
- **Numerator:** `extracted_pages = COUNT(TenderDocumentPage.id)` where `extraction_status == "SUCCEEDED"`.
- **Zero-Denominator:** `total_documents == 0` -> `status = "NOT_STARTED"`, `completion_pct = None`.
- **Status Precedence:** `NOT_STARTED` (0 docs or all `UPLOADED`) -> `REQUIRES_ATTENTION` (`failed_documents > 0` or `failed_or_empty_pages > 0`) -> `IN_PROGRESS` (`processing_documents > 0` or `missing_pages > 0`) -> `COMPLETE`.

## Dimension 2 — Requirement Review Progress
- **Denominator:** `eligible_requirements = COUNT(TenderRequirement)` where `review_status != "SUPERSEDED"`.
- **Numerator:** `currently_reviewed = confirmed_count + rejected_count` where `provenance_status != "SOURCE_CHANGED"`. Invalidated decisions are **excluded** from `currently_reviewed`.
- **Zero-Denominator:** `eligible_requirements == 0` -> `status = "NOT_STARTED"`, `completion_pct = None`.
- **Status Precedence:** `NOT_STARTED` -> `REQUIRES_ATTENTION` (`invalidated_count > 0` or `unresolved_provenance_count > 0`) -> `COMPLETE` (`currently_reviewed == eligible_requirements`) -> `IN_PROGRESS`.

## Dimension 3 — Evidence and Checklist Coverage
- **Denominator:** Unique `(requirement_id, evidence_type)` pairs across `TenderRequirementEvidence` (prevents regeneration inflation).
- **Numerator:** Unique pairs where `mapping_status == "CONFIRMED"` and parent requirement `provenance_status != "SOURCE_CHANGED"`.
- **Zero-Denominator:** `0` expectations -> `NOT_APPLICABLE` if `eligible_requirements == 0` else `NOT_STARTED`, `completion_pct = None`.
- **Status Precedence:** `NOT_STARTED`/`NOT_APPLICABLE` -> `REQUIRES_ATTENTION` (`invalidated_count > 0` or `needs_review_count > 0`) -> `COMPLETE` (`confirmed + rejected == eligible` and `requirements_without_evidence == 0`) -> `IN_PROGRESS`.

## Dimension 4 — Conflict and Milestone Status
- **Counts:** Conflicts (`DETECTED`/`NEEDS_REVIEW`, `CONFIRMED`, `DISMISSED`, `RESOLVED`, invalidated), `outstanding_processing_failures`, `outstanding_provenance_issues`, and `DATE`-category important dates with source provenance (`NOT_AVAILABLE` when absent).
- **Status Precedence:** `BLOCKED` (`outstanding_processing_failures > 0` or `confirmed_conflicts > 0`) -> `REQUIRES_ATTENTION` (`awaiting_review_count > 0` or `invalidated_count > 0` or `outstanding_provenance_issues > 0`) -> `NOT_STARTED` (`0` conflicts and `0` requirements) -> `COMPLETE`.

## Overall Operational Status Precedence
1. Any dimension `BLOCKED` -> `BLOCKED`
2. Any dimension `REQUIRES_ATTENTION` -> `REQUIRES_ATTENTION`
3. All dimensions `NOT_STARTED` or `NOT_APPLICABLE` -> `NOT_STARTED`
4. `d1 == COMPLETE`, `d2 == COMPLETE`, `d3 in (COMPLETE, NOT_APPLICABLE)`, `d4 == COMPLETE` -> `READY_FOR_REVIEW`
5. Otherwise -> `IN_PROGRESS`
