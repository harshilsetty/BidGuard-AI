# TenderLens Workspace Architecture

## Overview
The unified **TenderLens Workspace** (`/tenders/[id]/workspace`) organizes Phase 2.0A–2.0E capabilities around the single selected `tenderId` using URL-synced tabs (`?tab=...`) and BidGuard's existing design system (`#101C32`, `#1769AA`, `#E9EEF5`).

## Reused Components
- `TenderDocumentsPanel` (Phase 2.0A/2.0B: secure multi-PDF upload, processing enqueue, polling, retry, page viewer)
- `TenderRequirementsPanel` (Phase 2.0C/2.0D: paginated requirements, taxonomy filters, provenance verification, evidence mapping)
- `TenderConflictsPanel` (Phase 2.0D: cross-document conflicts & potential amendments)
- `TenderReviewWorkspace` (Phase 2.0E/2.0E.2: review queue, rationale-backed decisions, assignment/reassignment, append-only history)
- `WorkspacePrimitives` (`StatusIndicator`, `LoadingState`, `ErrorState`, `EmptyState`)

## Workspace Tabs
1. **Overview (`overview`)**: Authoritative tender metadata, organization context, document/processing status, requirement counts, conflict/evidence totals, and human-review workload progress (explicitly distinguishing AI processing completion from human procurement approval).
2. **Documents & Processing (`documents`)**: Embeds `TenderDocumentsPanel`.
3. **Requirements & Provenance (`requirements`)**: Embeds `TenderRequirementsPanel`.
4. **Conflicts (`conflicts`)**: Embeds `TenderConflictsPanel` with contextual navigation to Requirements & Human Review.
5. **Evidence Mappings (`evidence`)**: Consolidated view of AI-suggested, human-confirmed, rejected, and needs-review evidence mappings via `fetchTenderLensReviewQueue(tenderId, { object_type: "EVIDENCE" })`, with lazy detail drilldown and navigation to Human Review.
6. **Human Review (`review`)**: Embeds `TenderReviewWorkspace`.

