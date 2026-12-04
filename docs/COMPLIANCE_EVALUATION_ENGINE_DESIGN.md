# BidGuard Compliance — Evaluation Engine Design

## 1. Layered Deterministic-First Pipeline

```mermaid
flowchart TD
    L1["1. Extraction Layer (LLM / OCR -> Candidate JSON)"] --> L2["2. Evidence Normalization Layer (Typed Payload, Dates, Currency, Quote Check)"]
    L2 --> L3["3. Matching Layer (Deterministic Type/Entity + AI Candidate Suggestions)"]
    L3 --> L4["4. Deterministic Validation Layer (Versioned Rules)"]
    L4 --> L5["5. Assessment Layer (7 Independent Dimensions + Explanation)"]
    L5 --> L6["6. Human Review Layer (Append-Only ReviewDecision)"]
```

**Core Invariant:** LLMs assist only in Layer 1 (candidate extraction) and Layer 3 (candidate link suggestion). Layers 2, 4, and 5 are strictly deterministic; Layer 6 owns final legal/procurement decisions.

## 2. Explicit Requirement-Level Satisfaction Statuses & Transition Rules

| Status | Meaning & Conditions | Prohibited Auto-Transitions |
| :--- | :--- | :--- |
| `NOT_SUBMITTED` | No bidder document/evidence linked for any expected evidence of the requirement. | Must NOT auto-mark bidder ineligible (`NON_COMPLIANT`). |
| `INSUFFICIENT_EVIDENCE` | Document exists or is linked, but required fields (amount, validity date, entity) are missing or OCR failed. | Missing value must NOT auto-pass. |
| `NEEDS_REVIEW` | `source_quote_verified=False`, low extraction confidence, AI-suggested link unconfirmed, or contradictory values across documents. | Must NOT silently upgrade to `COMPLIANT`. |
| `PARTIALLY_COMPLIANT` | Some expected evidence items satisfied, others missing/unconfirmed (e.g., 2 of 3 years turnover). | Must NOT silently upgrade to `COMPLIANT`. |
| `NON_COMPLIANT` | Deterministic rule proves requirement threshold/deadline/validity violated (e.g., turnover Rs. 300L < Rs. 400L, certificate expired before bid cutoff) on verified evidence. | Requires human confirmation before final tender action. |
| `COMPLIANT` | All expected evidence present, `source_quote_verified=True`, deterministic rules pass, zero unresolved contradictions. | Unverified document / LLM text alone cannot produce `COMPLIANT`. |
| `NOT_APPLICABLE` | Requirement explicitly marked optional/waived or inapplicable to bidder category (e.g., MSE exemption) and confirmed by reviewer. | Never inferred silently by AI. |

## 3. Deterministic Rule Specifications

| Rule ID | Version | Inputs | Evaluation Logic | Output / Missing / Error Behavior | Human Review |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `RULE_DOC_PRESENCE` | `1.0` | `TenderRequirementEvidence[]`, linked `BidderExtractedEvidence[]` | Verify each mandatory expected `evidence_type` has ≥1 non-rejected link | `COMPLIANT` if all present; `PARTIALLY_COMPLIANT` if partial; `NOT_SUBMITTED` if 0; error → `NEEDS_REVIEW` | Required if `PARTIAL`/`NOT_SUBMITTED` |
| `RULE_NUMERIC_THRESHOLD` | `1.0` | Requirement threshold (`min`/`max`, unit, currency), normalized `structured_payload.amount` | Convert to canonical unit (INR / Lakhs), compare `extracted >= required` (or `<=` for max) | `COMPLIANT` / `NON_COMPLIANT`; missing/unparseable amount → `INSUFFICIENT_EVIDENCE`; conflicting amounts → `NEEDS_REVIEW` | Required on fail or conflict |
| `RULE_DATE_VALIDITY` | `1.0` | `valid_from`, `valid_until`, tender submission deadline / evaluation reference date | Check `valid_from <= ref_date <= valid_until` | `VALID_IN_WINDOW` → `COMPLIANT`; expired → `NON_COMPLIANT` (`EXPIRED`); missing date → `INSUFFICIENT_EVIDENCE` | Required if expired or ambiguous |
| `RULE_EXPERIENCE_COUNT` | `1.0` | Required contract count & lookback years, normalized PO/completion certificates (distinct contract IDs & dates) | Filter contracts within lookback window; count deduplicated contracts | `COMPLIANT` if `count >= required`; `PARTIALLY_COMPLIANT` if `0 < count < required`; `NOT_SUBMITTED` if 0 | Required on partial/ambiguous |
| `RULE_IDENTIFIER_MATCH` | `1.0` | Submission entity GSTIN/PAN/Name, extracted `issuing_entity` / identifier | Exact normalized string match after whitespace/case canonicalization | Match → `CONSISTENCY_VERIFIED`; mismatch → `NEEDS_REVIEW` (potential third-party/contradictory doc) | Mandatory on mismatch |
| `RULE_DECLARATION_PRESENCE` | `1.0` | Required undertaking/declaration type, extracted declaration evidence + signature/seal flag | Presence of matching declaration text + `source_quote_verified=True` | `COMPLIANT` if verified; unverified quote → `NEEDS_REVIEW`; missing → `NOT_SUBMITTED` | Required if unverified |

## 4. Edge-Case Handling

- **Contradictory Documents** (e.g., Turnover Rs. 500L in CA cert vs Rs. 320L in balance sheet): Record both in `contradictions_json`, set `requirement_satisfaction_status = NEEDS_REVIEW`, never average or pick the higher figure silently.
- **Expired Certificates / Ambiguous Dates**: Set `validity_status = EXPIRED` or `UNDETERMINED`, escalate to `NON_COMPLIANT` (if clearly expired) or `NEEDS_REVIEW` (if ambiguous).
- **External Authenticity**: `authenticity_status` defaults to `UNVERIFIED_DOCUMENT` or `CONSISTENCY_VERIFIED`; `EXTERNAL_VERIFIED` is reserved for future authorized registry adapters.
