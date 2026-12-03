# Phase 2.0H.2 — Live Application Extraction Report

## 1. Deployment Configuration Used

- **Effective Provider URL**: `https://integrate.api.nvidia.com/v1` (`NVIDIA_BASE_URL`)
- **Effective Model**: `nvidia/nemotron-3.5-bolt-e4b` (configured via `NVIDIA_MODEL` environment variable on API/worker startup; `config.py` unchanged)
- **Health Check (`GET /api/v1/health/nvidia`)**: `{"status": "HEALTHY", "model": "nvidia/nemotron-3.5-bolt-e4b", "latency_ms": 320.37, "response_sample": "OK"}`

## 2. Normal Application Workflow Execution (Runtime-Verified)

Executed end-to-end against isolated `uvicorn` (`bidguard_fresh_test`) + production `next start` (`http://localhost:3000`):

1. **Authentication (`POST /api/v1/auth/login`)**: Signed in as isolated `PROCUREMENT_OFFICER` (`Org A`).
2. **Tender & PDF Upload (`POST /api/v1/tenders/upload`)**: Uploaded 2-page synthetic non-Golden-Demo PDF (`live-ai-validation.pdf`, Tender `e542f2ab-8820-4543-b83b-be4952cb2e91`).
3. **Async Page Extraction (`POST /api/v1/tenders/{id}/documents/{doc_id}/process`)**: Claimed and completed by `TenderProcessingWorkerManager` (`status: SUCCEEDED`); 2 pages persisted.
4. **Async Requirement Extraction (`POST /api/v1/tenders/{id}/documents/{doc_id}/extract-requirements`)**: Claimed and completed by `TenderProcessingWorkerManager` (`status: SUCCEEDED`, wall-clock latency `25.7s`); server log recorded live `POST https://integrate.api.nvidia.com/v1/chat/completions "HTTP/1.1 200 OK"`.
5. **Persisted Requirements (`GET /api/v1/tenders/{id}/requirements`)**: **6** requirements persisted and retrieved (`ELIG-01`, `FIN-01`, `FIN-02`, `EXP-01`, `SUB-01`, `TECH-01`), **5/6** `source_quote_verified=True` (`DRAFT`), **1/6** `source_quote_verified=False` automatically flagged `NEEDS_REVIEW` (`FIN-02`).
6. **TenderLens Frontend Verification**: Headless Chrome CDP navigated to `/tenders/{id}/workspace?tab=requirements` and rendered all 6 extracted requirements (`Total: 6`, `Drafts: 5`, `Needs Review: 1`).
