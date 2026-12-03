# Phase 2.0H.1 — Baseline and Change Plan

## 1. Repository & Environment Baseline

- **Branch / HEAD**: `main` @ `2eb8dacc5d50dc45a3860c5e6a30dc60464288c2`
- **Working tree**: 23 uncommitted entries preserved in place (`git status --short`).
- **Database**: PostgreSQL running on `localhost:5432`, Alembic head `0013_human_review_decisions`, `bidguard_app` (`NOSUPERUSER`, `NOBYPASSRLS`), 9/9 tables with `FORCE ROW LEVEL SECURITY`.
- **Browser availability**: `C:\Program Files\Google\Chrome\Application\chrome.exe` and `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe` present; Python `websockets` installed for direct CDP automation against isolated temporary user data.
- **NVIDIA NIM provider state**:
  - `NVIDIA_API_KEY`: configured (`True`, value redacted)
  - `NVIDIA_BASE_URL`: `https://integrate.api.nvidia.com/v1`
  - `NVIDIA_MODEL` (configured default): `openai/gpt-oss-20b`
  - Live `GET /v1/models`: 31 active NIM models returned; `openai/gpt-oss-20b` is **not** present (`False`), explaining the `410 Gone` failure on the default model. Active NIM models include `nvidia/nemotron-3.5-lightning-30b-a3b`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, `nvidia/nemotron-3.5-bolt-e4b`, `nvidia/nemotron-3-ultra-550b-a55b`, and `nvidia/nemotron-3.5-super-vl-120b-a12b`.

---

## 2. Change Plan (Narrowly Scoped to Phase 2.0H.1)

1. **Workstream B — Readiness Dimension 3 (`EVIDENCE_COVERAGE`) Semantic Clarification**:
   - **Root cause**: `backend/app/services/readiness_service.py` computes `d3_pct = min(100.0, round((confirmed_ev / total_ev) * 100.0, 2))` (confirmed mappings among *currently mapped* expectations), whereas `d3_status` requires `reqs_without_ev == 0` for `COMPLETE`. When `reqs_without_ev > 0`, `d3_reasons` remained empty (only `d3_warnings` was populated), producing `IN_PROGRESS` + `100.0%` without an explicit `incomplete_reasons` explanation.
   - **Targeted fix**:
     - Keep `completion_pct` as confirmed mappings among mapped expectations (zero-safe `0.0` when `total_ev == 0`), add `mapped_requirements` and `total_requirements` to `counts`, and append an explicit reason to `d3_reasons` when `reqs_without_ev > 0` explaining that `reqs_without_ev` requirement(s) have no mapped evidence expectations yet (`completion_pct` reflects confirmed mappings among mapped expectations only).
     - Clarify Dimension 3 labels in `frontend/src/components/TenderLensWorkspace.tsx` so users see mapped vs. unmapped requirements distinctly alongside confirmed mappings.
     - Add 7 focused D3 test cases in `backend/test_phase2_0g_readiness.py`.
2. **Workstream C — Live AI Provider Validation**:
   - Inspect `TenderRequirementExtractionService.extract_from_pages` in `backend/app/services/requirement_extractor.py`.
   - Confirm fail-closed `410 Gone` on default `openai/gpt-oss-20b` (preserving `config.py` fail-closed default) and run a controlled non-Golden-Demo extraction check against an active NIM model (`nvidia/nemotron-3.5-lightning-30b-a3b`) in an isolated in-memory check, recording latency, JSON schema validity, and source-grounding behavior.
3. **Workstream A — Real Browser E2E Verification**:
   - Launch isolated `uvicorn` (`127.0.0.1:8000`, `bidguard_fresh_test`) and `next start` (`127.0.0.1:3000`).
   - Run real headless Chrome CDP E2E across all 11 journeys, capturing screenshots and console/network observations, then cleanly tear down temporary processes.
4. **Workstreams D & E — Security, Regression & Frozen Golden Demo**:
   - Run full backend pytest suite against `bidguard_fresh_test`, frontend `tsc --noEmit`, `npm test`, `npm run build`, and frozen Golden Demo regression (`GEM/2026/B/8912450`).
   - Publish all remaining Phase 2.0H.1 reports.
