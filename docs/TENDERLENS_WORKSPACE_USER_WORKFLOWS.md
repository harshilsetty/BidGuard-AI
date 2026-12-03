# TenderLens Workspace User Workflows

## 1. End-to-End Officer Journey
1. **Open Tender Workspace:** Navigate to `/tenders/[id]/workspace` (from `/tenders/[id]/clauses` or direct URL).
2. **Inspect Overview:** Review tender ID, title, organization, creation timestamp, document count, processing state (`Not started` / `Processing` / `Completed` / `Failed` / `Requires attention`), requirement/conflict/evidence totals, and human-review progress.
3. **Upload & Process Documents (`?tab=documents`):** Upload PDFs, enqueue async extraction, monitor progress, or retry failed jobs.
4. **Inspect Requirements & Provenance (`?tab=requirements`):** Filter by category, mandatory status, review status, or source document; verify source page quotations and provenance status (`VERIFIED`, `PARTIALLY_VERIFIED`, `SOURCE_CHANGED`).
5. **Inspect Conflicts (`?tab=conflicts`):** Review detected cross-document mismatches and potential corrigendum amendments; jump to Human Review to confirm, dismiss, or resolve.
6. **Inspect Evidence Mappings (`?tab=evidence`):** Distinguish `SUGGESTED`, `CONFIRMED`, `REJECTED`, and `NEEDS_REVIEW` expected bidder evidence mappings without inferring bidder document authenticity.
7. **Human Review & Assignment (`?tab=review`):** Filter queue, assign/reassign eligible reviewers (`user:manage`), submit rationale-backed decisions (`evaluation:override`), inspect `SOURCE_INVALIDATED` warnings, and audit append-only `ReviewDecision` history.

## 2. Read-Only Role (`AUDITOR`) Journey
- Can inspect Overview, Documents, Requirements, Conflicts, Evidence, and Review Queue/History (`audit:read`).
- Mutation controls (`upload`, `extract`, `detect`, `assign`, `decide`) are hidden in UI and rejected with `403 Forbidden` by the backend.

