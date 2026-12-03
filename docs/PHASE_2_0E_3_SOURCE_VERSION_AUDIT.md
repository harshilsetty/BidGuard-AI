# Phase 2.0E.3 Source-Version Integrity Audit (P1-2 & P2-2)

**Inspected & Probed Sources:** `tender_processing_worker.py`, `review_service.py`, `requirement_provenance_service.py`, `requirement_conflict_service.py`, `requirement_evidence_service.py`, `test_phase2_0e_2_remediation.py`, and Phase 2.0E.3 adversarial probes on `bidguard_fresh_test`.

---

## 1. Extraction-Time SHA-256 Verification (`tender_processing_worker.py`)
- At `REQUIREMENT_EXTRACTION` start (lines 469-486), `_verify_stored_doc_hash_sync` hashes the on-disk file (`64 KiB` chunks) and raises `SOURCE_CHANGED_DURING_EXTRACTION` if it mismatches `doc.sha256_hash`.
- Before publishing requirements (line 537 & lines 541-549), it re-verifies the on-disk file hash AND checks `current_doc.sha256_hash != extraction_sha256` inside the finalization transaction alongside `ownership_generation == expected_gen`.
- Newly extracted `TenderRequirement` rows persist `source_document_sha256=extraction_sha256`.
- **Non-Critical Observation (P3-A):** A theoretical OS-level file replacement *between* `_verify_stored_doc_hash_sync` (line 537) and `await db.commit()` is not locked at the filesystem level (though DB `sha256_hash` and `ownership_generation` are checked inside the transaction), and live worker mid-extraction mutation was verified by static code inspection rather than a live worker test.

---

## 2. Invalidation Behavior (Empirically Verified on `bidguard_fresh_test`)
- **`CONFIRMED` & `REJECTED` requirements:** When `d1.sha256_hash` changed, `verify_and_get_provenance` set `provenance_status = "SOURCE_CHANGED"` and `invalidate_for_source_change` transitioned both `CONFIRMED` (`test_phase2_0e_2_remediation.py`) and `REJECTED` (`2.0E.3` probe) requirements to `NEEDS_REVIEW`, incremented `review_version`, and appended `SOURCE_INVALIDATED` in `ReviewDecision` + `AuditLog` while preserving prior `ReviewDecision` rows.
- **Conflicts (`DISMISSED`, `RESOLVED`, `CONFIRMED`):** Dependent conflicts transitioned to `NEEDS_REVIEW` with `review_version += 1` and `SOURCE_INVALIDATED` history.
- **Evidence (`CONFIRMED`, `REJECTED`):** Dependent evidence mappings transitioned to `NEEDS_REVIEW` with `review_version += 1`.
- **Selective Scope & Idempotency:** Unaffected requirement `r_unaff` on `d_other` remained `CONFIRMED`; re-running `verify_and_get_provenance` created zero duplicate `SOURCE_INVALIDATED` rows.

**Result:** **P1-2 & P2-2 FIXED** (with P3-A observation noted).
