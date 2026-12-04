# BidGuard Compliance — Bidder Evidence & Submission Lifecycle

## 1. End-to-End Lifecycle Workflow

```mermaid
flowchart LR
    A["1. Select Tender & Create BidSubmission"] --> B["2. Upload Bidder PDFs (SHA-256)"]
    B --> C["3. Async PAGE_EXTRACTION (PyMuPDF/OCR)"]
    C --> D["4. Async EVIDENCE_EXTRACTION (LLM + Schema)"]
    D --> E["5. Deterministic Normalization & Quote Verification"]
    E --> F["6. Many-to-Many Evidence-to-Requirement Linking"]
    F --> G["7. Deterministic Compliance Rule Evaluation"]
    G --> H["8. Human Review & Append-Only ReviewDecision"]
    H --> I["9. Versioned ComplianceAssessmentSnapshot"]
```

## 2. Reusing Existing Document Processing Infrastructure

Rather than duplicating `tender_upload_service.py`, `pdf_extractor.py`, `ocr_engine.py`, or `TenderProcessingWorkerManager`:
- **Upload & Integrity:** Extend `tender_upload_service.py` helpers (`stream_validate_and_store_pdf`, `sanitize_pdf_filename`) with a submission-scoped storage path (`uploads/{org_id}/submissions/{submission_id}/{doc_id}.pdf`) and SHA-256 deduplication per submission.
- **Persistent Async Jobs:** Generalize `TenderProcessingJob` (or add nullable `bid_submission_id` and `bidder_document_id` with `job_type` values `BIDDER_PAGE_EXTRACTION` and `BIDDER_EVIDENCE_EXTRACTION`) so the **same** `TenderProcessingWorkerManager` with **ownership-generation fencing** (`0009_job_ownership_generation`), lease recovery, and retry limits executes bidder jobs safely.

## 3. Change-Propagation & Invalidation Rules

No assessment may silently remain valid when its inputs change:

| Change Event | Impact on Existing State |
| :--- | :--- |
| **TenderRequirement edited or invalidated by Corrigendum** | Linked `ComplianceAssessment` rows for that requirement across active submissions are marked `is_stale = true`, `human_review_status = PENDING_REVIEW` (if previously `CONFIRMED`), and require re-evaluation. |
| **New BidderDocument uploaded / replaced** | Triggers `BIDDER_PAGE_EXTRACTION` → `BIDDER_EVIDENCE_EXTRACTION`; previous `DRAFT`/`NEEDS_REVIEW` evidence from old SHA-256 is superseded; linked assessments marked `is_stale = true`. |
| **BidderExtractedEvidence edited or rejected by human** | Linked `ComplianceAssessment` rows marked `is_stale = true` for deterministic re-evaluation. |
| **Evaluation rule version incremented** | New `ComplianceAssessmentSnapshot` created on re-run with updated `rule_version`; prior snapshot preserved immutably. |
| **Human review decision recorded** | Appends immutable `ReviewDecision` row; increments `review_version` on `ComplianceAssessment` using optimistic concurrency. |

## 4. Document Authenticity vs. Extraction vs. External Verification

- **Document Extraction:** OCR/text extraction succeeded. *Does not prove authenticity or compliance.*
- **Consistency Validation:** Internal cross-checks (e.g., entity name matches submission org, dates are coherent, quote matches source page).
- **Document Authenticity Verification:** Tamper/digital signature forensics (post-MVP).
- **External Registry Verification:** Live lookup against official registries (GSTN, MCA, Udyam, PAN, GeM, Banks) — **deferred to post-MVP** and requires official API access, credentials, legal authorization, third-party agreements, and manual fallback where APIs are unavailable.
