# Phase 2.0H.2 — Failure & Recovery Validation Report

## 1. Provider & Extraction Failure Modes (Verified Fail-Closed)

Executed against `TenderRequirementExtractionService` and `NvidiaClient`:

| Scenario | Observed Behavior | Result |
| :--- | :--- | :--- |
| **Invalid API key** | Live NIM returned `403 Authorization failed`; raised `RequirementExtractionProviderError` without credential leakage | **PASS (Fail-Closed)** |
| **Unavailable model** | Live NIM returned `404 page not found`; raised `RequirementExtractionProviderError` | **PASS (Fail-Closed)** |
| **HTTP 410 retired model (`openai/gpt-oss-20b`)** | Live NIM returned `410 Gone`; raised `RequirementExtractionProviderError` | **PASS (Fail-Closed)** |
| **HTTP 429 rate limiting** | Raised `RequirementExtractionProviderError` without fabricated output | **PASS (Fail-Closed)** |
| **Provider timeout** | Raised `RequirementExtractionProviderError` (`LLM extraction provider timed out or failed to respond.`) | **PASS (Fail-Closed)** |
| **Malformed structured response** | Raised `RequirementExtractionProviderError` (`LLM extraction output was not valid JSON.`) | **PASS (Fail-Closed)** |
| **Invalid category + unsupported quote** | Bogus category normalized to `UNCLASSIFIED`; `source_quote_verified=False`; automatically flagged `NEEDS_REVIEW` | **PASS** |

## 2. Async Worker, Retry & Ownership-Generation Fencing (`bidguard_fresh_test`)

Executed `python -m pytest -v test_phase2_0b_2_fencing.py test_phase2_0b_async_processing.py test_phase2_0c_requirements.py`: **7 passed, 0 failed, 18 warnings (13.79s)**:

- `test_phase2_0b_2_adversarial_stale_worker_fencing_under_bidguard_app` — PASSED (stale worker generation cannot overwrite finalized job state)
- `test_phase2_0b_job_lifecycle_pages_retry_and_security` — PASSED (retry recovery and job lifecycle)
- `test_phase2_0b_lease_recovery_scanned_ocr_and_integrity_failures` — PASSED (lease recovery on worker restart and integrity failure handling)
- `test_phase2_0b_postgres_rls_jobs_and_pages_under_bidguard_app` — PASSED
- `test_phase2_0c_extraction_validation_grounding_and_injection_defense` — PASSED
- `test_phase2_0c_async_api_versioning_and_tenant_security` — PASSED
- `test_phase2_0c_postgres_rls_under_bidguard_app` — PASSED
