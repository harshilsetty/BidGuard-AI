# BidGuard Compliance — Product Specification

## 1. Product Vision & Boundary

**BidGuard Compliance** is Module 2 of the BidGuard platform. While **TenderLens** (Module 1) establishes *what the procuring authority requires* (`TenderRequirement` + `TenderRequirementEvidence`), **BidGuard Compliance** evaluates *how well a bidder's submitted documents and extracted evidence satisfy those requirements*.

**Core Product Principle:**
> Every compliance assessment must be traceable to actual bidder evidence, the relevant tender requirement, and an explainable evaluation rule.

## 2. Module Separation

| Concern | TenderLens (Module 1) | BidGuard Compliance (Module 2) |
| :--- | :--- | :--- |
| **Primary Question** | What does the tender require? | Does the bidder's evidence satisfy those requirements? |
| **Input Documents** | NIT, Technical Specs, BoQ, Corrigenda | Bidder certificates, financials, POs, declarations, tech sheets |
| **Core Outputs** | `TenderRequirement`, `TenderRequirementEvidence`, Readiness | `BidSubmission`, `BidderExtractedEvidence`, `ComplianceAssessment` |
| **Integration Contract** | Exposes confirmed/active requirements & expected evidence | Reads TenderLens requirements; never mutates TenderLens definitions |

## 3. Core Capabilities

1. **Bid Submission Management**: Create, version/amend, and track a bidder organization's participation in a specific tender.
2. **Bidder Document Intake**: Secure PDF upload, SHA-256 hashing, tenant-scoped storage, and configurable document classification.
3. **Asynchronous Processing & Evidence Extraction**: Reuse the hardened async job & worker fencing pipeline to extract pages and normalize structured `BidderExtractedEvidence` with page-level provenance.
4. **Many-to-Many Evidence-to-Requirement Linking**: Support one document supporting multiple requirements and one requirement requiring multiple evidence items.
5. **Deterministic-First Compliance Evaluation**: Execute versioned rules across independent dimensions (availability, relevance, completeness, validity, authenticity, satisfaction, human review) — never an opaque AI score.
6. **Deficiency & Contradiction Detection**: Flag missing evidence (`NOT_SUBMITTED`), expired certificates, numeric shortfalls, and cross-document contradictions without silently disqualifying a bidder.
7. **Human Review & Decision Ledger**: Record reviewer accept/reject/override/request-clarification decisions in an append-only ledger with optimistic concurrency (`review_version`).
8. **Assessment Versioning & Invalidation**: Re-evaluate or invalidate impacted assessments whenever tender requirements, corrigenda, bidder documents, or rule versions change.

## 4. MVP vs. Later Enhancements

- **MVP (Phases 2.1B–2.1G):** Submission creation, bidder document upload, async page & evidence extraction, evidence normalization, requirement-to-evidence linking, deterministic evaluation engine, missing/conflicting evidence detection, source provenance, human review, versioned assessment history, tenant-safe APIs and UI.
- **Deferred (Post-MVP):** Live external statutory registry integrations (GSTN/MCA/Udyam/PAN/GeM/Bank), advanced fraud/tamper forensics, consortium/JV split-share intelligence, cross-tender reusable credential vault, predictive bid-win analytics, automated bid-package assembly.
