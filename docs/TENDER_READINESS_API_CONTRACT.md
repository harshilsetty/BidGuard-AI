# Tender Readiness API Contract

## Endpoint
`GET /api/v1/tenders/{tender_id}/readiness`
- **Auth & RBAC:** `require_permission("tender:read")` + `get_authorized_tender` (404 cross-tenant, 401 unauthenticated, 403 missing permission/deactivated).
- **Side Effects:** Read-only, zero DB writes, zero LLM calls.
- **Response (`TenderReadinessResponse`):**
  - `tender_id`, `assessed_at`, `rules_version` (`"2.0G.1"`), `label` (`"Tender Intelligence Readiness"`), `overall_status`
  - `extraction_completeness`, `requirement_review`, `evidence_coverage`, `conflict_and_milestones` (each with `status`, `completion_pct: Optional[float]`, `counts`, `incomplete_reasons`, `warnings`)
  - `important_dates`: list of `{ label, extracted_value, source_document_id, source_document_name, source_page_number, verification_status }`
  - `checklist`: actionable items derived from actual DB state with target workspace tab (`documents`, `requirements`, `conflicts`, `evidence`, `review`).
