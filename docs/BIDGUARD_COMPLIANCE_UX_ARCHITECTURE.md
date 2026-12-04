# BidGuard Compliance — Frontend UX Architecture

## 1. Navigation & Workspace Integration

Consistent with the existing `TenderLensWorkspace.tsx` (`?tab=...` URL persistence, `#EAF2FA` / `#101C32` / `#1769AA` enterprise design system, `<LoadingState>` / `<ErrorState>` patterns), BidGuard Compliance introduces a dedicated **Submission Workspace** linked from each tender's TenderLens Workspace (`Bidders & Submissions`):

- **Primary Route:** `/tenders/[id]/submissions/[submissionId]` (plus `/tenders/[id]/submissions` index).
- **URL-Persisted Tabs (`?tab=...`):**
  1. `overview` — Submission metadata, document processing summary, and 7-dimension compliance breakdown (no opaque single score).
  2. `documents` — Bidder PDF upload, category tagging, SHA-256 status, async processing progress, and page viewer.
  3. `evidence` — Normalized `BidderExtractedEvidence` library with `source_quote_verified` badges and exact page provenance.
  4. `mapping` — Many-to-many `RequirementEvidenceLink` matrix connecting TenderLens `TenderRequirement` expectations to submitted bidder evidence.
  5. `assessment` — Requirement-by-requirement `ComplianceAssessment` table showing 7 independent dimensions, `rule_id`/`rule_version`, missing items, contradictions, and stale indicators.
  6. `review` — Human Review Queue (`NEEDS_REVIEW`, overrides, clarification requests, `review_version` conflict handling).
  7. `history` — Append-only `ComplianceAssessmentSnapshot` and `ReviewDecision` audit timeline.

## 2. Evidence Traceability Drill-Down

Every assessment row provides a one-click traceability drawer:
```
Compliance Result (status + rule_id + explanation)
  → Tender Requirement (code + normalized statement)
  → Expected Evidence (TenderRequirementEvidence)
  → Linked Bidder Evidence (structured payload + confidence)
  → Original Bidder Document + Exact Page & Highlighted Quotation
```

## 3. UI Guardrails
- No empty placeholder routes, no fabricated compliance percentages, and no silent auto-pass badges on unverified documents.
- Preserve existing `/tenders/[id]/bidders`, `/clauses`, `/compliance` legacy Golden Demo routes untouched.
