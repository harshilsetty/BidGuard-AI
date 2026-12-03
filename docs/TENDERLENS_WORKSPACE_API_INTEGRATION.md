# TenderLens Workspace API Integration

All workspace data originates from existing authoritative backend endpoints (no duplicate APIs introduced):

| Workspace Area | Frontend Client Helper | Backend Endpoint | Notes |
|---|---|---|---|
| **Overview** | `fetchTenderDetail`, `fetchTenderDocuments`, `fetchTenderRequirements(..., { limit: 1 })`, `fetchTenderConflicts(..., 1, 0)`, `fetchTenderReviewWorkload` | `GET /api/v1/tenders/{id}`, `/documents`, `/requirements`, `/conflicts`, `/review-workload` | Uses `limit=1` for totals without fetching full requirement/page lists |
| **Documents** | `TenderDocumentsPanel` (`uploadTenderDocument`, `processTenderDocument`, `fetchTenderJobStatus`, `retryTenderJob`) | `/api/v1/tenders/{id}/documents*`, `/jobs/*` | Never exposes internal storage paths |
| **Requirements** | `TenderRequirementsPanel` (`fetchTenderRequirements`, `fetchRequirementProvenance`, `fetchRequirementEvidenceMappings`) | `/api/v1/tenders/{id}/requirements*` | Server-side pagination and filters |
| **Conflicts** | `TenderConflictsPanel` (`fetchTenderConflicts`, `detectTenderConflicts`) | `/api/v1/tenders/{id}/conflicts`, `/detect-conflicts` | Deterministic, non-autonomous |
| **Evidence** | `fetchTenderLensReviewQueue(id, { object_type: "EVIDENCE" })` | `GET /api/v1/tenders/{id}/tenderlens-review-queue` | Lazy-loaded, filterable by status |
| **Human Review** | `TenderReviewWorkspace` (`fetchTenderLensReviewQueue`, `submitTenderReviewDecision`, `assignTenderReviewer`, `fetchTenderReviewHistory`) | `/tenderlens-review-queue`, `/review-decisions`, `/review-assignments`, `/review-history` | Optimistic concurrency (`review_version`) + RBAC |

