# Phase 2.0G.1 Readiness Calculation Audit

**Inspected & Runtime-Verified Source:** `backend/app/services/readiness_service.py` (`TenderReadinessService.assess_tender_readiness`, `rules_version = "2.0G.1"`).

---

## 1. Dimension-by-Dimension Verification

### Dimension 1 — Extraction Completeness (`readiness_service.py:100-175`)
- **Numerator / Denominator:** `extracted_pages` (`TenderDocumentPage.extraction_status == "SUCCEEDED"`) / `expected_pages` (`SUM(COALESCE(TenderDocument.total_pages, 0))`), falling back to `completed_docs / total_docs` only when `expected_pages == 0`.
- **Zero-Denominator:** `total_documents == 0` -> `NOT_STARTED`, `completion_pct = None`.
- **Runtime Probe (`bidguard_fresh_test`):** `d1` (2 pages: 1 `SUCCEEDED`, 1 `FAILED`) + `d2` (2 pages, `FAILED`) yielded `REQUIRES_ATTENTION`, `25.0%` (`1/4` pages).

### Dimension 2 — Requirement Review Progress (`readiness_service.py:177-225`)
- **Inclusion / Exclusion:** Includes `TenderRequirement` where `review_status != "SUPERSEDED"`; excludes `SOURCE_CHANGED` / `SOURCE_INVALIDATED` from `currently_reviewed_requirements`.
- **Runtime Probe (`bidguard_fresh_test`):** `1 SUPERSEDED` + `1 DRAFT` yielded `total_requirements = 1`; `test_phase2_0g_readiness.py` verified `CONFIRMED` + `REJECTED` = `100.0%`, dropping to `50.0%` (`REQUIRES_ATTENTION`) after source invalidation.

### Dimension 3 — Evidence and Checklist Coverage (`readiness_service.py:227-290`)
- **Deduplication:** Deduplicates by `(requirement_id, evidence_type)`.
- **Numerator:** Only currently valid `CONFIRMED` mappings (parent requirement `provenance_status != "SOURCE_CHANGED"`).
- **Runtime Probe (`bidguard_fresh_test`):** `SUGGESTED` only -> `IN_PROGRESS`, `0.0%`; `test_phase2_0g_readiness.py` verified duplicate `(req_date.id, "SELF_DECLARATION")` collapsed to `total_expectations = 2`, `100.0%`; empty set -> `NOT_APPLICABLE`, `None`.

### Dimension 4 — Conflict and Milestone Status (`readiness_service.py:292-360`)
- **Status Precedence:** `BLOCKED` (`failed_docs > 0` or `confirmed_conflicts > 0`) -> `REQUIRES_ATTENTION` (`awaiting_confs > 0` or `invalidated_confs > 0` or `outstanding_prov_issues > 0`) -> `NOT_STARTED` -> `COMPLETE`.
- **Overall Status (`readiness_service.py:362-377`):** `BLOCKED` > `REQUIRES_ATTENTION` > `NOT_STARTED` > `READY_FOR_REVIEW` > `IN_PROGRESS`. No composite percentage exists.

---

## 2. Determinism, Zero-Side-Effect & Query Count (Runtime Verified)
- **SQL Query Count:** `7` bounded queries (uses `GROUP BY` on `TenderDocumentPage.extraction_status`; never loads `extracted_text`).
- **Zero-Side-Effect Snapshot:** Row counts across `tender_requirements`, `tender_requirement_evidence`, `tender_requirement_conflicts`, `review_decisions`, and `audit_logs` were identical before and after `GET /readiness` (`Zero-side-effect match: True`).
- **Zero LLM Calls:** Static inspection confirms `readiness_service.py` imports only SQLAlchemy models and `datetime`.
