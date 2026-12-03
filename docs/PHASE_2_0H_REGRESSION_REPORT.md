# Phase 2.0H Regression & Golden Demo Report

**Target Test Database:** `bidguard_fresh_test` (PostgreSQL 16 + pgvector, Alembic `0013_human_review_decisions`).  
**`gem_compliance`:** Never used for pytest.

---

## 1. Regression Suites Executed (`Automated-Test Verified`)

| Suite | Command | Scope | Result |
|---|---|---|---|
| **Full Backend Suite** | `python -m pytest -v --tb=short` | `bidguard_fresh_test` | **348 passed, 30 warnings in 292.34s (0:04:52)** |
| **Frontend TypeScript** | `npx tsc --noEmit` | `frontend/` | **0 errors** |
| **Frontend Unit Tests** | `npm test` (`sucrase-node tests/auth.test.ts`) | `frontend/` | **16 passed, 0 failed** (`128.3788ms`) |
| **Next.js Production Build** | `npm run build` | `frontend/` | **Succeeded** (11/11 routes, `/tenders/[id]/workspace` `7.28 kB`, `132 kB` First Load JS) |

---

## 2. Golden Demo Frozen Regression (`Automated-Test Verified`)
`test_golden_demo_frozen_regression.py` passed inside the full 348-test suite; `backend/seed_golden_demo.py` and all frozen outputs remain unchanged:

| Bidder | PASS | FAIL | REVIEW | Standalone | Fused |
|---|---:|---:|---:|---:|---:|
| EnterpriseTech Solutions | 11 | 0 | 0 | 100.00 | 90.45 |
| Legacy Hardware | 1 | 9 | 1 | 53.41 | 40.45 |
| Apex Systems | 3 | 5 | 3 | 47.95 | 34.77 |
