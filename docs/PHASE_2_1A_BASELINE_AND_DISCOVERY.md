# Phase 2.1A — Baseline and Repository Discovery

## 1. Repository & Git Baseline

- **Branch:** `main`
- **HEAD:** `2eb8dacc5d50dc45a3860c5e6a30dc60464288c2`
- **Modified files (preserved from Phases 2.0G.2–2.0H.1):**
  - `backend/app/services/readiness_service.py`
  - `backend/test_phase2_0g_readiness.py`
  - `frontend/src/components/TenderLensWorkspace.tsx`
  - `frontend/tests/auth.test.ts`
- **Untracked files (preserved):** `frontend/src/lib/readiness-state.ts` and Phase 2.0G–2.0H.2 reports under `docs/`.
- **Database Configuration:** PostgreSQL 16 (`localhost:5432`, Alembic head `0013_human_review_decisions`), isolated test DB `bidguard_fresh_test`, `bidguard_app` non-superuser role with `FORCE ROW LEVEL SECURITY` on tenant-scoped tables.

## 2. Existing Architecture Discovery

### A. TenderLens (Phases 2.0A–2.0H.2)
- **Models (`backend/app/models/tender.py`):**
  - `Tender` (`tenders`)
  - `TenderDocument` (`tender_documents`) — SHA-256 integrity, tenant-scoped storage via `tender_upload_service.py`
  - `TenderProcessingJob` (`tender_processing_jobs`) — persistent DB queue with `ownership_generation` fencing (`0009_job_ownership_generation`)
  - `TenderDocumentPage` (`tender_document_pages`) — PyMuPDF + Tesseract OCR extracted pages
  - `TenderRequirement` (`tender_requirements`) — structured requirements, provenance status, `source_document_sha256`, `review_version`
  - `TenderRequirementSource` (`tender_requirement_sources`)
  - `TenderRequirementConflict` (`tender_requirement_conflicts`)
  - `TenderRequirementEvidence` (`tender_requirement_evidence`) — expected bidder evidence types mapped to requirements
  - `ReviewDecision` (`review_decisions`) — append-only human decision ledger protected by `trg_review_decisions_immutable` (`0013_human_review_decisions`)
- **Services:** `tender_upload_service.py`, `pdf_extractor.py`, `ocr_engine.py`, `tender_processing_worker.py`, `requirement_extractor.py`, `requirement_provenance_service.py`, `requirement_conflict_service.py`, `requirement_evidence_service.py`, `review_service.py`, `readiness_service.py`, `nvidia_client.py`.

### B. Legacy Phase 1 / Golden Demo Models (Frozen & Preserved)
- **Models:** `Bidder` (`bidders`), `BidDocument` (`bid_documents`), `DocumentChunk` (`document_chunks`), `TenderClause` (`tender_clauses`), `ComplianceEvaluation` (`compliance_evaluations`), `RecommendationAuditRecord` (`recommendation_audit_records`).
- **Services:** `bidder_ingestion.py`, `compliance_engine.py`, `deterministic_rules.py`, `scoring_service.py`, `evidence_fusion_service.py`, `cross_source_verifier.py`, `statutory_orchestrator.py`, `recommendation_service.py`.
- **Critical Boundary:** These legacy tables and services power the **frozen Golden Demo** (`GEM/2026/B/8912450`) and `/tenders/[id]/bidders`, `/clauses`, `/compliance`. **Phase 2.1 BidGuard Compliance MUST NOT alter or overload these legacy tables**, ensuring zero regression to Golden Demo invariants.

### C. Shared Enterprise Platform Infrastructure (Safe to Reuse)
- **Tenancy & Identity:** `Organization` (`organizations`), `User` (`users`), `Role`, `Permission`, `RolePermission`, `UserRole` (`rbac.py`, `rbac_service.py` with `SUPER_ADMIN`, `ORG_ADMIN`, `PROCUREMENT_OFFICER`, `AUDITOR`, `BIDDER`).
- **Security & Audit:** `AuditLog` (`audit_logs` with append-only immutability trigger), PostgreSQL `FORCE ROW LEVEL SECURITY` (`app.current_org_id`, `app.is_super_admin`).
- **Document & AI Infrastructure:** Streaming PDF validation + SHA-256 (`tender_upload_service.py`), `pdf_extractor.py` / `ocr_engine.py`, `TenderProcessingWorkerManager` (ownership-generation fencing), `NvidiaClient`.

### D. Frontend Architecture
- Next.js 15 App Router (`frontend/src/app/`), in-memory access token + HttpOnly refresh cookie (`auth-store.ts`, `api-client.ts`), unified `TenderLensWorkspace.tsx` (`?tab=...` URL-persisted state).
