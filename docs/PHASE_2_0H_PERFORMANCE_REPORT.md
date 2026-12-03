# Phase 2.0H Performance & Operational Behavior Report

**Measured Environment:** Local Windows host + PostgreSQL 16 (`bidguard_fresh_test`), isolated `ASGITransport` E2E run (2 PDFs, 3 pages total, 3 requirements, 1 conflict, 1 evidence mapping).

---

## 1. Measured Timings & Query Counts (`Runtime Verified`)

| Operation | Measured Duration | Notes |
|---|---|---|
| Primary PDF Upload (`POST /tenders/upload`) | `87.56 ms` | Includes streaming SHA-256 + PyMuPDF structural check + DB insert |
| Async Worker Page Extraction (2 docs, 3 pages) | `214.76 ms` | Real PyMuPDF extraction + `TenderDocumentPage` persistence |
| Provenance (3x) + Conflict Detection + Evidence Mapping | `288.49 ms` | Deterministic DB-backed checks |
| Human Review Workflow (assign + 5 decisions + queue) | `388.14 ms` | Includes optimistic-concurrency updates + `ReviewDecision` + `AuditLog` |
| Readiness Assessment (`GET /readiness`) | `52.84 ms` | `16` total SQL queries (auth/RBAC/RLS `set_config` + `get_authorized_tender` + 7 bounded `TenderReadinessService` queries); zero `extracted_text` loaded |

## 2. Operational Observations
- No N+1 query patterns in `TenderReadinessService` (uses SQL `GROUP BY` for page counts).
- Frontend `TenderDocumentsPanel` stops polling when jobs leave active statuses (`QUEUED`, `RUNNING`, `RETRY_WAIT`).
- Local test timings are not a claim of production-scale capacity.
