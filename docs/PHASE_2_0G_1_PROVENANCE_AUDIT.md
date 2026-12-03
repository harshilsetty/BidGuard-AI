# Phase 2.0G.1 Important Dates & Provenance Audit

**Inspected Source:** `backend/app/services/readiness_service.py:310-330`.

---

## 1. Findings
- **Source Grounding (Test & Static Verified):** `important_dates` are derived exclusively from `TenderRequirement` rows with `primary_category == "DATE"`, retaining `source_document_id`, `source_document_name` (from `TenderDocument.original_filename`), and `source_page_number`.
- **Verification Status Distinction:**
  - `SOURCE_CHANGED` when `r.provenance_status == "SOURCE_CHANGED"`
  - `VERIFIED` when `r.review_status == "CONFIRMED" and r.provenance_status == "VERIFIED"`
  - `EXTRACTED_UNVERIFIED` otherwise.
- **Missing Dates:** When no `DATE` requirements exist, `important_dates == []` and `warnings` reports `Important tender dates: NOT_AVAILABLE in verified/extracted DATE requirements.` No date is inferred from system time or LLMs.

### Finding P3-2: Competing `DATE` Requirements Do Not Surface Inline `DATE_MISMATCH` Cross-Link
- **Location:** `backend/app/services/readiness_service.py:310-330`
- **Behavior:** Multiple `DATE` requirements are all returned deterministically with their source document, page, and verification status, rather than selecting an arbitrary winner, but `ReadinessImportantDateResponse` does not include a boolean flag linking to an active `DATE_MISMATCH` conflict (conflicts are surfaced in Dimension 4).
- **Impact:** Minor UX clarity gap; Dimension 4 still blocks/flags `DATE_MISMATCH` conflicts.
