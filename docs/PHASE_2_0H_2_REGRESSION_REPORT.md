# Phase 2.0H.2 — Regression & Golden Demo Report

## 1. Focused Suites (`bidguard_fresh_test`)

- `test_phase2_0b_2_fencing.py`, `test_phase2_0b_async_processing.py`, `test_phase2_0c_requirements.py`: **7 passed, 0 failed, 18 warnings (13.79s)**.

## 2. Full Backend Suite (`bidguard_fresh_test`)

- `python -m pytest -v --tb=short`: **355 passed, 0 failed, 0 skipped, 30 warnings in 281.34s (0:04:41)**.

## 3. Frontend Regression

- `npx tsc --noEmit`: **0 errors**
- `npm test` (`sucrase-node tests/auth.test.ts`): **16 passed, 0 failed, 0 skipped**
- `npm run build`: **Passed** (`next build`, 10/10 static pages + dynamic routes)

## 4. Frozen Golden Demo Gate (`GEM/2026/B/8912450`)

- `python -m pytest -v test_golden_demo_frozen_regression.py` (`bidguard_fresh_test`): **4 passed, 0 failed, 15 warnings in 2.69s**.
- Preserved frozen evaluation invariants (unchanged):

| Bidder | PASS | FAIL | REVIEW | Standalone | Fused |
|---|---:|---:|---:|---:|---:|
| EnterpriseTech Solutions | 11 | 0 | 0 | 100.00 | 90.45 |
| Legacy Hardware | 1 | 9 | 1 | 53.41 | 40.45 |
| Apex Systems | 3 | 5 | 3 | 47.95 | 34.77 |
