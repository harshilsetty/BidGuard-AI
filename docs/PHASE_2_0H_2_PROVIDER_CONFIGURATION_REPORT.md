# Phase 2.0H.2 — Provider Configuration Audit Report

## 1. Configuration & Lifecycle Findings

| Aspect | Observed Implementation | Source |
| :--- | :--- | :--- |
| **Base URL** | `NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"` | `backend/app/core/config.py` |
| **Default Model** | `NVIDIA_MODEL = "openai/gpt-oss-20b"` (overridable via `NVIDIA_MODEL` env var) | `backend/app/core/config.py` |
| **Env Override** | Pydantic `BaseSettings` reads OS environment variables; no `backend/.env` file present; `docker-compose.yml` does not override `NVIDIA_MODEL` | `docker-compose.yml` |
| **Client Initialization** | `nvidia_client = NvidiaClient()` is instantiated as a module-level singleton at import/startup (`get_nvidia_client()`), while the underlying `AsyncOpenAI` client is created in `__init__` (if `NVIDIA_API_KEY` is set) or lazily via `_ensure_client()` | `backend/app/services/nvidia_client.py` |
| **Worker Configuration** | `TenderProcessingWorkerManager` runs inside the backend process lifecycle and calls `TenderRequirementExtractionService().extract_from_pages(...)` → `get_nvidia_client()`, sharing the exact `settings.NVIDIA_MODEL` and `settings.NVIDIA_BASE_URL` | `backend/app/services/tender_processing_worker.py` |
| **Fail-Closed Behavior** | Missing API key, HTTP 410 retired model, HTTP 429, timeouts, and invalid JSON raise `RequirementExtractionProviderError` and mark the job `FAILED` without fabricating requirements | `backend/app/services/requirement_extractor.py`, `tender_processing_worker.py` |

## 2. Live Model Revalidation

- Queried `GET https://integrate.api.nvidia.com/v1/models` with configured credentials (secret redacted).
- Returned **31** active models.
- `openai/gpt-oss-20b`: **Not present** (`False`).
- `nvidia/nemotron-3.5-bolt-e4b`: **Present** (`True`).
