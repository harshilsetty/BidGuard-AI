# Tender Readiness UX Design

- Integrated into `TenderLensWorkspace.tsx` (`overview` and dedicated `readiness` tab `?tab=readiness`).
- Displays the overall **Tender Intelligence Readiness** operational badge (no composite percentage or opaque score) plus explicit governance disclaimer.
- Renders 4 independent dimension cards (`Extraction Completeness`, `Requirement Review Progress`, `Evidence & Checklist Coverage`, `Conflict & Milestone Status`) with status badge, bounded percentage (or `N/A` when denominator is 0), counts, warnings, and direct tab navigation.
- Renders Important Dates with source document/page provenance (or `NOT_AVAILABLE`) and a data-backed Readiness Checklist where each item navigates directly to the corresponding workspace tab.
