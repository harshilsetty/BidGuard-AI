# Phase 2.0H Workflow Integration Report (Journeys A–E)

**Target Database:** `bidguard_fresh_test` (isolated test organization, users, and tender).

---

## Journey Summaries

- **Journey A — Document Upload & Async Processing (`API Verified` + `Runtime Verified`):**
  - Uploaded primary NIT PDF (`201 Created`) and Corrigendum PDF (`201 Created`).
  - Rejected invalid MIME/extension (`400 Bad Request`), corrupt PDF (`422 Unprocessable Entity`), and duplicate SHA-256 (`409 Conflict`).
  - Verified `storage_path` is omitted from document list API responses.
  - Enqueued `PAGE_EXTRACTION` jobs (`202 Accepted`) and executed real `claim_next_job_fenced` + `execute_claimed_job` PyMuPDF extraction (`SUCCEEDED`), persisting all pages.
  - **Minor P3 Observation (`WinError 32`):** On Windows, corrupt PDF cleanup logged a transient file-handle lock warning (`tender_upload_service.py`), though the `422` rejection succeeded.
- **Journey B — Requirement Extraction (`API Verified` + `Runtime Verified`):**
  - Enqueued `REQUIREMENT_EXTRACTION` (`202 Accepted`) and ran the worker.
  - **External Provider Observation (P2-1):** The configured NVIDIA NIM model `openai/gpt-oss-20b` returned `HTTP/1.1 410 Gone` (`reached its end of life on 2026-11-18T08:00:00Z`). The worker transitioned the job conservatively to `FAILED` (`LLM_PROVIDER_ERROR`) rather than fabricating a zero-requirement `SUCCEEDED` result.
- **Journey C — Provenance, Conflicts & Evidence (`API Verified` + `Runtime Verified`):**
  - Multi-tier provenance verified `VERIFIED` for NIT (`FIN-01`, `DATE-01`) and Corrigendum (`FIN-02`).
  - Cross-document conflict detection identified `1` conflict; evidence mapping generated `TURNOVER_CERTIFICATE` (`SUGGESTED`).
- **Journey D — Human Review (`API Verified` + `Runtime Verified`):**
  - Assigned `FIN-01` (`200 OK`), confirmed `FIN-01` & `DATE-01`, rejected `FIN-02`, resolved conflict (`RESOLVE`), and confirmed evidence (`CONFIRM`), with append-only `ReviewDecision` history preserved.
- **Journey E — Readiness Assessment (`API Verified` + `Runtime Verified`):**
  - `GET /readiness` returned `IN_PROGRESS` (`D1: COMPLETE 100.0%`, `D2: COMPLETE 100.0%`, `D3: IN_PROGRESS 100.0%` due to unmapped `r2`/`r3`, `D4: COMPLETE`) deterministically across repeated calls.
