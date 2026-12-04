# BidGuard Compliance — Security, Tenancy & RLS Design

## 1. Multi-Tenant Visibility & Access Matrix

BidGuard Compliance involves two distinct organizational perspectives:
1. **Procuring Organization (`tender.organization_id`)**: Owns the tender, requirements, and compliance evaluation/review workflow.
2. **Bidder Organization (`bid_submission.bidder_organization_id`)**: Owns its submitted bid, uploaded commercial documents, and extracted evidence.

| Actor / Role | Own Submission & Docs | Other Bidders' Docs/Evidence | Tender Requirements | Compliance Assessments | Human Review Decisions |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Bidder (`BIDDER` / Org Member of `bidder_org`)** | Read & Write (while `DRAFT` / `DOCUMENTS_UPLOADED`) | **DENIED (404 / RLS)** | Read (published tender) | Read own explainable summary | Read finalized decisions on own submission |
| **Procurement Officer (`PROCUREMENT_OFFICER` of `procuring_org`)** | N/A | Read all submissions **for own org's tenders only** | Read & Write | Run & Read | Record & Assign (`ReviewDecision`) |
| **Auditor (`AUDITOR` of `procuring_org`)** | N/A | Read-only (own org's tenders) | Read-only | Read-only | Read-only (`audit:read`, `audit:export`) |
| **Cross-Tenant Org (`Org C`, unrelated)** | **DENIED (404 / RLS)** | **DENIED (404 / RLS)** | **DENIED (404 / RLS)** | **DENIED (404 / RLS)** | **DENIED (404 / RLS)** |

**Strict Isolation Rule:** One bidder organization must **never** see another bidder organization's `BidSubmission`, `BidderDocument`, `BidderExtractedEvidence`, or `ComplianceAssessment`.

## 2. PostgreSQL `FORCE ROW LEVEL SECURITY` Policy Design

Reuse the existing session-variable pattern (`app.current_org_id`, `app.is_super_admin`) with `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` on all new Phase 2.1 tables:

- **`bid_submissions`**:
  - `USING` / `WITH CHECK`: `SUPER_ADMIN_EXPR OR bidder_organization_id = TENANT_ORG_EXPR OR procuring_organization_id = TENANT_ORG_EXPR` (with API-layer RBAC restricting `BIDDER` writes to `bidder_organization_id = current_user.organization_id`).
- **`bidder_documents`, `bidder_document_pages`, `bidder_extracted_evidences`, `requirement_evidence_links`, `compliance_assessments`, `compliance_assessment_snapshots`**:
  - Dual-tenant RLS via `EXISTS (SELECT 1 FROM bid_submissions bs WHERE bs.id = <row>.bid_submission_id AND (bs.bidder_organization_id = TENANT_ORG_EXPR OR bs.procuring_organization_id = TENANT_ORG_EXPR))` (or `SUPER_ADMIN_EXPR`).
- **Storage Isolation**:
  - Bidder files stored under `uploads/{bidder_organization_id}/submissions/{bid_submission_id}/{document_id}.pdf` with `resolve_tenant_storage_path` path-traversal protection and SHA-256 verification.
- **Audit & Decision Immutability**:
  - Reuse `AuditLog` (`audit_logs`) and `ReviewDecision` (`review_decisions` with `trg_review_decisions_immutable`, extending `object_type` to support `COMPLIANCE_ASSESSMENT`, `EXTRACTED_EVIDENCE`, and `EVIDENCE_LINK`).
