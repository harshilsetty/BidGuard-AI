# Phase 2.0H.2 — Extraction Quality Evaluation Report

## 1. Ground-Truth Document & Reference Set

Evaluated on a synthetic, non-Golden-Demo 2-page PDF (`live-ai-validation.pdf`) containing **6** manually labelled requirements:

1. `ELIG` (`CERTIFICATION`): ISO 9001:2015 quality management certification
2. `FIN` (`FINANCIAL_THRESHOLD`): Minimum average annual turnover of Rs. 400 Lakhs over 3 years
3. `FIN` (`OTHER` / EMD): Earnest Money Deposit (EMD) of Rs. 1,50,000
4. `TECH` (`TECHNICAL_SPECIFICATION`): ICU ventilators supporting invasive/non-invasive modes with 4 hours internal battery backup
5. `DATE` (`DEADLINE`): Bid submission deadline `2026-12-29 at 17:00 IST`
6. `EXP` (`EXPERIENCE`): At least 3 similar medical equipment supply contracts in government hospitals in past 5 years

## 2. Measured Results

| Metric | Result | Notes |
| :--- | :--- | :--- |
| **Expected requirements** | **6** | Manually labelled clauses |
| **Extracted requirements** | **6** | `ELIG-01`, `FIN-01`, `FIN-02`, `EXP-01`, `SUB-01`, `TECH-01` |
| **Semantic clause coverage** | **6 / 6 (100% clause-level)** | All 6 clauses represented; automated keyword matcher scored **5 / 6** (`0.8333`) because `TECH-01` omitted `"4 hours internal battery backup"` in `normalized_statement` |
| **Precision (automated keyword / strict)** | **0.8333** (`5/6`) | `1.0000` (`6/6`) at clause-topic level; `TECH-01` dropped battery backup detail |
| **Recall (automated keyword / strict)** | **0.8333** (`5/6`) | `1.0000` (`6/6`) at clause-topic level |
| **Category accuracy** | **0.80** (`4/5` keyword-matched) | `ELIG`, `FIN`, `FIN`, `EXP`, `TECH` matched expected categories; deadline clause was categorized as `SUB` (`SUBMISSION_INSTRUCTION`) instead of `DATE` |
| **Source grounding (`source_quote_verified`)** | **5 / 6 (83.3%)** | `FIN-02` failed exact quote verification and was correctly flagged `NEEDS_REVIEW` (`45%` confidence) |
| **Unsupported / fabricated extraction** | **0** | Zero hallucinated clauses |
| **Worker latency** | **25.7s** | Full async job enqueue-to-`SUCCEEDED` |

## 3. Limitations

- Evaluation used a clean 2-page synthetic PDF (not noisy scanned multi-column procurement PDFs).
- Schema validity and `source_quote_verified=True` do not guarantee complete semantic fidelity: `TECH-01` had `source_quote_verified=True` while omitting the secondary battery-backup constraint from `normalized_statement`.
- Human review (`DRAFT` / `NEEDS_REVIEW` workflow) remains essential before confirmation.
