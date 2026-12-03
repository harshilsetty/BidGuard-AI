# Phase 2.0G.2 Baseline and Change Plan

**Baseline Branch / HEAD:** `main` @ `1504bc8b622781a9d1c51750f7da42ef327b0c14`  
**Audit Finding Addressed:** `P2-1` from `docs/PHASE_2_0G_1_ACCEPTANCE_AUDIT.md`  
**Scope:** Frontend-only remediation; zero backend, calculation, database, RLS, or Golden Demo changes.

---

## 1. Root Cause Confirmed
- `frontend/src/components/TenderLensWorkspace.tsx:145` calls `fetchTenderReadiness(tenderId).catch(() => null)`, converting API errors (`401`, `403`, `404`, `500`, network failure) into `null`.
- `TenderLensWorkspace.tsx:368` renders `{!readiness ? <LoadingState ... /> : ...}`, leaving the Readiness tab stuck on `<LoadingState>` whenever `/readiness` fails.
- Additionally, `readiness` was not explicitly cleared/guarded against out-of-order responses when `tenderId` changes.

## 2. Change Plan
1. Create `frontend/src/lib/readiness-state.ts` with:
   - `ReadinessState` (`status: "loading" | "success" | "error"`, `data`, `error`)
   - `classifyReadinessError(err)` mapping network/401/403/404/500 errors to safe user-facing messages without exposing internal details
   - `createReadinessController(fetcher)` using monotonic request IDs and disposal tracking so stale requests or unmounted components cannot overwrite newer `tenderId` state.
2. Update `frontend/src/components/TenderLensWorkspace.tsx` to use `readinessState` and render `<LoadingState>`, `<ErrorState onRetry={loadReadiness} />`, and the readiness view distinctly.
3. Add 12+ focused deterministic tests (including deferred-promise race tests) in `frontend/tests/auth.test.ts`.
