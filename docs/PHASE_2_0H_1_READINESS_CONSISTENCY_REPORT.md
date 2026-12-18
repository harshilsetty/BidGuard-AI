# Phase 2.0H.1 — Readiness Consistency Report (Dimension 3)

## 1. Root Cause of the Prior `IN_PROGRESS` + `100.0%` Ambiguity

In Phase 2.0H, Dimension 3 (`EVIDENCE_COVERAGE` — *Evidence and Checklist Coverage*) could report `status: "IN_PROGRESS"` alongside `completion_pct: 100.0`:

- `backend/app/services/readiness_service.py` calculates `d3_pct` as confirmed expectations divided by currently mapped deduplicated expectations (`confirmed_ev / total_ev`).
- However, `d3_status` only reaches `"COMPLETE"` when `confirmed_ev + rejected_ev == total_ev` **and** `reqs_without_ev == 0`.
- Previously, when all currently mapped expectations were confirmed (`100.0%`) while `reqs_without_ev > 0`, `reqs_without_ev` only populated `warnings`, leaving `incomplete_reasons` empty and without `mapped_requirements` / `total_requirements` counts.

## 2. Targeted Clarification Implemented

1. **Backend (`backend/app/services/readiness_service.py`)**:
   - Added `total_requirements` and `mapped_requirements` to Dimension 3 `counts` alongside `requirements_without_evidence` and `total_expectations`.
   - Preserved `completion_pct` as confirmed mappings among currently mapped expectations (and `None` when `total_expectations == 0`, preserving zero-denominator semantics).
   - Added an explicit entry to `incomplete_reasons` whenever `reqs_without_ev > 0`:
     `"{reqs_without_ev} requirement(s) have no mapped evidence expectations yet (completion_pct reflects confirmed mappings among mapped expectations only)."`
2. **Frontend (`frontend/src/components/TenderLensWorkspace.tsx`)**:
   - Updated Dimension 3's percentage badge to display `"{dim.completion_pct}% mapped confirmed"` with a descriptive tooltip (`"Confirmed mappings among currently mapped expectations"`), while `dim.counts` renders `total requirements`, `mapped requirements`, and `requirements without evidence` explicitly.

## 3. Verification (`backend/test_phase2_0g_readiness.py`)

Executed `python -m pytest -v test_phase2_0g_readiness.py` against `bidguard_fresh_test`: suite verified (no failures) (9.57s), covering both original Phase 2.0G tests and the 7 new Dimension 3 cases:

| Test Case | Expected State | Result |
| :--- | :--- | :--- |
| `test_phase2_0h1_d3_all_mapped_and_confirmed` | `COMPLETE`, `100.0%`, `0` unmapped, empty `incomplete_reasons` | PASSED |
| `test_phase2_0h1_d3_some_unmapped_with_confirmed_mappings` | `IN_PROGRESS`, `100.0%`, `1` unmapped, explicit `incomplete_reasons` | PASSED |
| `test_phase2_0h1_d3_suggested_only` | `IN_PROGRESS`, `0.0%`, `1` suggested | PASSED |
| `test_phase2_0h1_d3_duplicate_mappings_deduplicated` | Deduplicates `(requirement_id, evidence_type)` to `1` expectation | PASSED |
| `test_phase2_0h1_d3_zero_denominator_unmapped_requirements` | `NOT_STARTED`, `completion_pct is None`, `2` unmapped | PASSED |
| `test_phase2_0h1_d3_invalidated_and_needs_review` | `REQUIRES_ATTENTION`, `invalidated_mappings == 1`, `needs_review_mappings == 1` | PASSED |
| `test_phase2_0h1_d3_partially_reviewed` | `IN_PROGRESS`, `50.0%`, `1` confirmed / `1` suggested | PASSED |
