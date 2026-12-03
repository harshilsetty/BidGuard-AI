# Phase 2.0F Baseline and Change Plan

**Baseline Branch / HEAD:** `main` @ `2c3a9b1abbf0a752a7ca69f973525f06956b9d38`  
**Prior Audit:** `docs/PHASE_2_0E_3_ACCEPTANCE_AUDIT.md` (CONDITIONAL PASS — preserved untouched)  
**Database Revisions:** `gem_compliance` and `bidguard_fresh_test` at `0013_human_review_decisions` (no schema migration required).

---

## 1. Existing Architecture & Gaps Identified
- `/tenders/[id]/clauses` (`frontend/src/app/tenders/[id]/clauses/page.tsx`) currently stacks `TenderDocumentsPanel`, `TenderRequirementsPanel`, `TenderConflictsPanel`, and `TenderReviewWorkspace` vertically on one long page alongside legacy clause editing.
- There is no unified tender overview summarizing authoritative document processing, requirement extraction, provenance, conflict, evidence mapping, and human review status in one place.
- There is no URL-synced, refresh-safe tabbed navigation (`Overview -> Documents & Processing -> Requirements & Provenance -> Conflicts -> Evidence Mappings -> Human Review`) or contextual cross-module navigation.

## 2. Minimal Safe Change Plan
1. Add `frontend/src/components/TenderLensWorkspace.tsx` reusing `TenderDocumentsPanel`, `TenderRequirementsPanel`, `TenderConflictsPanel`, `TenderReviewWorkspace`, and `WorkspacePrimitives` without duplicating backend APIs or business logic.
2. Add refresh-safe route `frontend/src/app/tenders/[id]/workspace/page.tsx` (`?tab=overview|documents|requirements|conflicts|evidence|review`) with breadcrumbs and contextual navigation.
3. Add a direct navigation entry from `/tenders/[id]/clauses` to `/tenders/[id]/workspace` while preserving all existing `/tenders/[id]/clauses` behavior.
4. Extend `frontend/tests/auth.test.ts` with Phase 2.0F workspace API integration & permission-gating tests.

