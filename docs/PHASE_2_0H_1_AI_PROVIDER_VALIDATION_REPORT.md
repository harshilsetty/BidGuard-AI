# Phase 2.0H.1 — Live AI Provider Validation Report

## 1. Environment & Endpoint Inspection

- **Configured Provider**: NVIDIA NIM (`NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1`)
- **Credentials**: `NVIDIA_API_KEY` configured (`True`, secret value not logged)
- **Configured Default Model**: `openai/gpt-oss-20b` (`backend/app/core/config.py`)
- **Live `/v1/models` Check**: Returned **31** active NIM models. The configured default `openai/gpt-oss-20b` is **not** present (`False`).

## 2. Controlled Live Extraction Validation (Non-Golden-Demo)

Executed `TenderRequirementExtractionService.extract_from_pages(...)` on a synthetic 1-page tender excerpt containing 4 procurement clauses (ISO 9001:2015 certification, Rs. 250 Lakhs turnover, Rs. 50,000 EMD, and `2026-12-30` deadline):

1. **Default Configured Model (`openai/gpt-oss-20b`) — Fail-Closed Verification**:
   - NVIDIA NIM returned HTTP **410 Gone**: `"The model 'openai/gpt-oss-20b' has reached its end of life on 2026-11-18T08:00:00Z and is no longer available."`
   - `TenderRequirementExtractionService` failed closed in **0.54s** by raising `RequirementExtractionProviderError` (`"LLM extraction provider timed out or failed to respond."`) without fabricating or silently approving requirements.
   - `backend/app/core/config.py` was **not** modified; the fail-closed default behavior remains intact.

2. **Active NIM Model Validation (`nvidia/nemotron-3.5-lightning-30b-a3b` vs. `nvidia/nemotron-3.5-bolt-e4b`)**:
   - `nvidia/nemotron-3.5-lightning-30b-a3b` timed out after **30.67s** under the 30s window timeout and failed closed with `RequirementExtractionProviderError`.
   - `nvidia/nemotron-3.5-bolt-e4b` (tested via isolated in-memory `NvidiaClient(model="nvidia/nemotron-3.5-bolt-e4b")` override, no repo config mutation) succeeded in **13.87s**:
     - Extracted **4** requirements (`ELIG-01`, `FIN-01`, `FIN-02`, `DATE-01`), matching the 4 clauses in the synthetic excerpt.
     - Validated strict JSON schema and category/type classification (`ELIG/CERTIFICATION`, `FIN/FINANCIAL_THRESHOLD`, `FIN/OTHER`, `DATE/DEADLINE`).
     - Grounding check: **4/4** (`source_quote_verified=True`).

## 3. Operational Conclusion

- **Pipeline code**: Verified healthy against live NVIDIA NIM when pointed at an active, low-latency NIM model (`nvidia/nemotron-3.5-bolt-e4b`).
- **Deployment prerequisite**: Production/staging environments must configure `NVIDIA_MODEL` via environment settings to an active NIM model (e.g., `nvidia/nemotron-3.5-bolt-e4b`) because `openai/gpt-oss-20b` reached EOL on `2026-11-18T08:00:00Z` and returns `410 Gone`.
