# Phase 2.0H Baseline and Integration Plan

**Repository:** `harshilsetty/BidGuard-AI`  
**Branch / HEAD:** `main` @ `2eb8dacc5d50dc45a3860c5e6a30dc60464288c2`  
**Database Revisions:** `gem_compliance` and `bidguard_fresh_test` both at `0013_human_review_decisions`; `bidguard_app` (`rolsuper=False`, `rolbypassrls=False`); 9/9 TenderLens/audit tables with `FORCE ROW LEVEL SECURITY`.

---

## 1. Phase 2.0A–2.0G.2 Dependency Map

| Phase | Capability | Integration Responsibility |
|---|---|---|
| **2.0A** | Secure upload | Bounded streaming PDF validation, SHA-256, tenant-scoped storage, no path disclosure |
| **2.0B** | Async processing | Durable `tender_processing_jobs`, lease/heartbeat, PyMuPDF + OCR page persistence |
| **2.0B.2** | Worker fencing | `ownership_generation` atomic claim/stage/finalize fencing |
| **2.0C** | Requirement extraction | Source-grounded `TenderRequirement` extraction from persisted pages |
| **2.0D** | Provenance & conflicts | Multi-tier quote verification, cross-document conflicts, deterministic evidence mappings |
| **2.0D.2** | Audit integrity | Append-only `audit_logs` trigger, soft member deactivation, isolated `bidguard_fresh_test` |
| **2.0E** | Human review | Optimistic concurrency (`review_version`), rationale validation, append-only `review_decisions` |
| **2.0E.2** | Review remediation | Non-overlapping `/tenderlens-review-queue`, `SOURCE_INVALIDATED` cascade, assignee `evaluation:override` check |
| **2.0F** | TenderLens Workspace | Unified URL-synced workspace (`/tenders/[id]/workspace`) reusing modular panels |
| **2.0G** | Readiness | Deterministic 4-dimension `GET /readiness` (`EXTRACTION_COMPLETENESS`, `REQUIREMENT_REVIEW`, `EVIDENCE_COVERAGE`, `CONFLICT_AND_MILESTONES`) |
| **2.0G.2** | Error handling | Explicit `loading`/`success`/`error` state machine + monotonic request-ID race protection |

## 2. End-to-End Workflow Diagram

```mermaid
flowchart LR
  A["2.0A Secure PDF Upload"] --> B["2.0B/2.0B.2 Async Worker (PyMuPDF + Fencing)"]
  B --> C["2.0C Requirement Extraction"]
  C --> D["2.0D Provenance, Conflicts & Evidence"]
  D --> E["2.0E/2.0E.2 Human Review & Source Invalidation"]
  E --> G["2.0G/2.0G.2 Deterministic Readiness & Error States"]
  A -.-> F["2.0F Unified TenderLens Workspace"]
  B -.-> F
  C -.-> F
  D -.-> F
  E -.-> F
  G -.-> F
```
