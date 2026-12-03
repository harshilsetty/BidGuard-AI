# Phase 2.0H.2 — Baseline and Change Plan

## 1. Repository & Environment Baseline

- **Branch / HEAD**: `main` @ `2eb8dacc5d50dc45a3860c5e6a30dc60464288c2`
- **Working Tree**: Preserved in place (`readiness_service.py`, `test_phase2_0g_readiness.py`, `TenderLensWorkspace.tsx`, `auth.test.ts`, plus Phase 2.0G–2.0H.1 docs).
- **Database**: PostgreSQL on `localhost:5432`; test execution targets `bidguard_fresh_test` only (`gem_compliance` untouched).
- **Provider Baseline (`app.core.config.Settings`)**:
  - `NVIDIA_BASE_URL`: `https://integrate.api.nvidia.com/v1`
  - `NVIDIA_MODEL` (default): `openai/gpt-oss-20b`
  - `NVIDIA_API_KEY`: configured in environment (`True`, value redacted)
  - `backend/.env`: not present (`False`)
- **Live `/v1/models` Revalidation**:
  - Total active NIM models returned: **31**
  - `openai/gpt-oss-20b` present: **False** (EOL `2026-11-18T08:00:00Z`, returns HTTP `410 Gone`)
  - `nvidia/nemotron-3.5-bolt-e4b` present: **True**

## 2. Validation Plan

1. **Provider Configuration**: Set `NVIDIA_MODEL=nvidia/nemotron-3.5-bolt-e4b` via process environment when launching API/worker (without hardcoding into `config.py`), verify `/v1` health and effective model identifier.
2. **Normal Application Workflow**: Authenticate via `/api/v1/auth/login`, create isolated tender, upload a non-Golden-Demo tender PDF, run `PAGE_EXTRACTION` and `REQUIREMENT_EXTRACTION` via normal API + `TenderProcessingWorkerManager`, verify persisted requirements, provenance, API retrieval, and TenderLens UI rendering in headless Chrome.
3. **Extraction Quality**: Evaluate persisted output against a manually labelled non-Golden-Demo ground-truth requirement set (precision, recall, category accuracy, source grounding, latency).
4. **Failure & Recovery**: Validate invalid key, unavailable model, HTTP 410, HTTP 429, timeout, malformed JSON, invalid category, unsupported quote, worker restart, retry recovery, and stale-generation fencing.
5. **Regression & Golden Demo**: Run full backend suite (`bidguard_fresh_test`), frontend (`tsc`, `npm test`, `npm run build`), and frozen Golden Demo gate (`GEM/2026/B/8912450`).
