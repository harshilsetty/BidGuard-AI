from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tender import (
    ReviewDecision,
    TenderDocument,
    TenderDocumentPage,
    TenderProcessingJob,
    TenderRequirement,
    TenderRequirementConflict,
    TenderRequirementEvidence,
)

RULES_VERSION = "2.0G.1"


class TenderReadinessService:
    """Deterministic, read-only, non-LLM Tender Intelligence Readiness calculator."""

    @classmethod
    async def assess_tender_readiness(cls, db: AsyncSession, tender_id: UUID) -> Dict[str, Any]:
        # 1. Documents & page-level SQL aggregation (never loads page text)
        docs = (
            await db.execute(
                select(TenderDocument).where(TenderDocument.tender_id == tender_id)
            )
        ).scalars().all()
        doc_map = {d.id: d for d in docs}

        page_counts_rows = (
            await db.execute(
                select(
                    TenderDocumentPage.extraction_status,
                    func.count(TenderDocumentPage.id),
                )
                .join(TenderDocument, TenderDocument.id == TenderDocumentPage.tender_document_id)
                .where(TenderDocument.tender_id == tender_id)
                .group_by(TenderDocumentPage.extraction_status)
            )
        ).all()
        page_counts: Dict[str, int] = {str(st): int(cnt) for st, cnt in page_counts_rows}

        # Latest job per document for processing/failure accuracy
        jobs = (
            await db.execute(
                select(TenderProcessingJob)
                .where(TenderProcessingJob.tender_id == tender_id)
                .order_by(TenderProcessingJob.created_at.desc())
            )
        ).scalars().all()
        latest_job_by_doc: Dict[Tuple[UUID, str], TenderProcessingJob] = {}
        for j in jobs:
            key = (j.tender_document_id, j.job_type)
            if key not in latest_job_by_doc:
                latest_job_by_doc[key] = j

        # 2. Requirements, conflicts, evidence, and SOURCE_INVALIDATED markers
        reqs = (
            await db.execute(
                select(TenderRequirement).where(
                    TenderRequirement.tender_id == tender_id,
                    TenderRequirement.review_status != "SUPERSEDED",
                )
            )
        ).scalars().all()
        req_map = {r.id: r for r in reqs}

        confs = (
            await db.execute(
                select(TenderRequirementConflict).where(
                    TenderRequirementConflict.tender_id == tender_id
                )
            )
        ).scalars().all()

        evs = (
            await db.execute(
                select(TenderRequirementEvidence)
                .where(TenderRequirementEvidence.tender_id == tender_id)
                .order_by(TenderRequirementEvidence.updated_at.desc())
            )
        ).scalars().all()

        inv_rows = (
            await db.execute(
                select(ReviewDecision.object_type, ReviewDecision.object_id).where(
                    ReviewDecision.tender_id == tender_id,
                    ReviewDecision.decision_type == "SOURCE_INVALIDATED",
                )
            )
        ).all()
        invalidated_ids: Dict[str, Set[UUID]] = {
            "REQUIREMENT": set(),
            "CONFLICT": set(),
            "EVIDENCE": set(),
        }
        for otype, oid in inv_rows:
            if otype in invalidated_ids:
                invalidated_ids[otype].add(oid)

        # ==================================================================
        # Dimension 1: Extraction Completeness
        # ==================================================================
        total_docs = len(docs)
        completed_docs = sum(1 for d in docs if d.processing_status == "READY")
        processing_docs = sum(
            1
            for d in docs
            if d.processing_status in ("QUEUED", "PROCESSING")
            or (
                (j := latest_job_by_doc.get((d.id, "PAGE_EXTRACTION"))) is not None
                and j.status in ("QUEUED", "RUNNING", "RETRY_WAIT")
            )
        )
        failed_docs = sum(
            1
            for d in docs
            if d.processing_status == "FAILED"
            or (
                d.processing_status != "READY"
                and (j := latest_job_by_doc.get((d.id, "PAGE_EXTRACTION"))) is not None
                and j.status == "FAILED"
            )
        )
        awaiting_docs = sum(1 for d in docs if d.processing_status == "UPLOADED")

        expected_pages = sum(int(d.total_pages or 0) for d in docs)
        extracted_pages = page_counts.get("SUCCEEDED", 0)
        failed_or_empty_pages = page_counts.get("FAILED", 0) + page_counts.get("EMPTY", 0)
        missing_pages = max(0, expected_pages - (extracted_pages + failed_or_empty_pages))

        d1_reasons: List[str] = []
        d1_warnings: List[str] = []
        if total_docs == 0:
            d1_status = "NOT_STARTED"
            d1_pct: Optional[float] = None
            d1_reasons.append("No tender documents have been uploaded.")
        else:
            if expected_pages > 0:
                d1_pct = min(100.0, round((extracted_pages / expected_pages) * 100.0, 2))
            else:
                d1_pct = min(100.0, round((completed_docs / total_docs) * 100.0, 2))
                d1_warnings.append("Document page counts are unavailable; percentage reflects document-level status.")

            if failed_docs > 0 or failed_or_empty_pages > 0:
                d1_status = "REQUIRES_ATTENTION"
                if failed_docs > 0:
                    d1_reasons.append(f"{failed_docs} document(s) failed processing.")
                if failed_or_empty_pages > 0:
                    d1_reasons.append(f"{failed_or_empty_pages} page(s) failed or yielded empty text.")
            elif processing_docs > 0:
                d1_status = "IN_PROGRESS"
                d1_reasons.append(f"{processing_docs} document(s) are currently processing.")
            elif completed_docs == 0 and awaiting_docs == total_docs:
                d1_status = "NOT_STARTED"
                d1_reasons.append(f"{awaiting_docs} uploaded document(s) are awaiting processing.")
            elif completed_docs == total_docs and missing_pages == 0:
                d1_status = "COMPLETE"
            else:
                d1_status = "IN_PROGRESS"
                if awaiting_docs > 0:
                    d1_reasons.append(f"{awaiting_docs} document(s) are awaiting processing.")
                if missing_pages > 0:
                    d1_reasons.append(f"{missing_pages} expected page(s) have not been extracted.")

        dim1 = {
            "dimension": "EXTRACTION_COMPLETENESS",
            "label": "Extraction Completeness",
            "status": d1_status,
            "completion_pct": d1_pct,
            "counts": {
                "total_documents": total_docs,
                "completed_documents": completed_docs,
                "processing_documents": processing_docs,
                "failed_documents": failed_docs,
                "awaiting_documents": awaiting_docs,
                "expected_pages": expected_pages,
                "extracted_pages": extracted_pages,
                "failed_or_empty_pages": failed_or_empty_pages,
                "missing_pages": missing_pages,
            },
            "incomplete_reasons": d1_reasons,
            "warnings": d1_warnings,
        }

        # ==================================================================
        # Dimension 2: Requirement Review Progress
        # ==================================================================
        total_reqs = len(reqs)
        confirmed_reqs = sum(
            1 for r in reqs if r.review_status == "CONFIRMED" and r.provenance_status != "SOURCE_CHANGED"
        )
        rejected_reqs = sum(
            1 for r in reqs if r.review_status == "REJECTED" and r.provenance_status != "SOURCE_CHANGED"
        )
        awaiting_reqs = sum(
            1 for r in reqs if r.review_status in ("DRAFT", "NEEDS_REVIEW", "NEEDS_CLARIFICATION")
        )
        invalidated_reqs = sum(
            1
            for r in reqs
            if r.provenance_status == "SOURCE_CHANGED"
            or (r.review_status == "NEEDS_REVIEW" and r.id in invalidated_ids["REQUIREMENT"])
        )
        unresolved_prov_reqs = sum(
            1
            for r in reqs
            if r.provenance_status in ("UNVERIFIED", "SOURCE_NOT_FOUND", "SOURCE_CHANGED", "PARTIALLY_VERIFIED")
        )

        currently_reviewed_reqs = confirmed_reqs + rejected_reqs
        d2_reasons: List[str] = []
        d2_warnings: List[str] = []

        if total_reqs == 0:
            d2_status = "NOT_STARTED"
            d2_pct: Optional[float] = None
            d2_reasons.append("Requirement extraction has not produced eligible requirements.")
        else:
            d2_pct = min(100.0, round((currently_reviewed_reqs / total_reqs) * 100.0, 2))
            if invalidated_reqs > 0 or unresolved_prov_reqs > 0:
                d2_status = "REQUIRES_ATTENTION"
                if invalidated_reqs > 0:
                    d2_reasons.append(f"{invalidated_reqs} requirement(s) invalidated by source changes require renewed review.")
                if unresolved_prov_reqs > 0:
                    d2_warnings.append(f"{unresolved_prov_reqs} requirement(s) have unverified or changed source provenance.")
            elif currently_reviewed_reqs == total_reqs:
                d2_status = "COMPLETE"
            else:
                d2_status = "IN_PROGRESS"
                d2_reasons.append(f"{awaiting_reqs} requirement(s) still require human review.")

        dim2 = {
            "dimension": "REQUIREMENT_REVIEW",
            "label": "Requirement Review Progress",
            "status": d2_status,
            "completion_pct": d2_pct,
            "counts": {
                "total_requirements": total_reqs,
                "confirmed_requirements": confirmed_reqs,
                "rejected_requirements": rejected_reqs,
                "awaiting_review_requirements": awaiting_reqs,
                "invalidated_requirements": invalidated_reqs,
                "unresolved_provenance_requirements": unresolved_prov_reqs,
                "currently_reviewed_requirements": currently_reviewed_reqs,
            },
            "incomplete_reasons": d2_reasons,
            "warnings": d2_warnings,
        }

        # ==================================================================
        # Dimension 3: Evidence and Checklist Coverage (deduplicated)
        # ==================================================================
        unique_evs: Dict[Tuple[UUID, str], TenderRequirementEvidence] = {}
        for ev in evs:
            key = (ev.requirement_id, ev.evidence_type)
            if key not in unique_evs:
                unique_evs[key] = ev
        dedup_evs = list(unique_evs.values())
        reqs_with_ev = {ev.requirement_id for ev in dedup_evs}
        reqs_without_ev = sum(1 for r in reqs if r.id not in reqs_with_ev)

        total_ev = len(dedup_evs)
        suggested_ev = sum(1 for e in dedup_evs if e.mapping_status == "SUGGESTED")
        confirmed_ev = sum(
            1
            for e in dedup_evs
            if e.mapping_status == "CONFIRMED"
            and (req_map.get(e.requirement_id) is None or req_map[e.requirement_id].provenance_status != "SOURCE_CHANGED")
        )
        rejected_ev = sum(1 for e in dedup_evs if e.mapping_status == "REJECTED")
        needs_review_ev = sum(1 for e in dedup_evs if e.mapping_status == "NEEDS_REVIEW")
        invalidated_ev = sum(
            1
            for e in dedup_evs
            if (e.mapping_status == "NEEDS_REVIEW" and e.id in invalidated_ids["EVIDENCE"])
            or (
                e.mapping_status == "CONFIRMED"
                and req_map.get(e.requirement_id) is not None
                and req_map[e.requirement_id].provenance_status == "SOURCE_CHANGED"
            )
        )

        d3_reasons: List[str] = []
        d3_warnings: List[str] = []
        if total_ev == 0:
            d3_status = "NOT_APPLICABLE" if total_reqs == 0 else "NOT_STARTED"
            d3_pct: Optional[float] = None
            d3_reasons.append(
                "No requirements exist to map evidence expectations."
                if total_reqs == 0
                else "No expected evidence mappings have been generated yet."
            )
        else:
            d3_pct = min(100.0, round((confirmed_ev / total_ev) * 100.0, 2))
            if invalidated_ev > 0 or needs_review_ev > 0:
                d3_status = "REQUIRES_ATTENTION"
                if invalidated_ev > 0:
                    d3_reasons.append(f"{invalidated_ev} evidence mapping(s) invalidated by source changes.")
                if needs_review_ev > 0:
                    d3_reasons.append(f"{needs_review_ev} evidence mapping(s) require human review.")
            elif confirmed_ev + rejected_ev == total_ev and reqs_without_ev == 0:
                d3_status = "COMPLETE"
            else:
                d3_status = "IN_PROGRESS"
                if suggested_ev > 0:
                    d3_reasons.append(f"{suggested_ev} AI-suggested mapping(s) await human confirmation.")
                if reqs_without_ev > 0:
                    d3_reasons.append(
                        f"{reqs_without_ev} requirement(s) have no mapped evidence expectations yet "
                        "(completion_pct reflects confirmed mappings among mapped expectations only)."
                    )
                    d3_warnings.append(f"{reqs_without_ev} requirement(s) have no mapped evidence expectations.")

        dim3 = {
            "dimension": "EVIDENCE_COVERAGE",
            "label": "Evidence and Checklist Coverage",
            "status": d3_status,
            "completion_pct": d3_pct,
            "counts": {
                "total_requirements": len(reqs),
                "mapped_requirements": len(reqs_with_ev),
                "total_expectations": total_ev,
                "suggested_mappings": suggested_ev,
                "confirmed_mappings": confirmed_ev,
                "rejected_mappings": rejected_ev,
                "needs_review_mappings": needs_review_ev,
                "invalidated_mappings": invalidated_ev,
                "requirements_without_evidence": reqs_without_ev,
            },
            "incomplete_reasons": d3_reasons,
            "warnings": d3_warnings,
        }

        # ==================================================================
        # Dimension 4: Conflict and Milestone Status + Important Dates
        # ==================================================================
        total_confs = len(confs)
        awaiting_confs = sum(1 for c in confs if c.status in ("DETECTED", "NEEDS_REVIEW"))
        confirmed_confs = sum(1 for c in confs if c.status == "CONFIRMED")
        dismissed_confs = sum(1 for c in confs if c.status == "DISMISSED")
        resolved_confs = sum(1 for c in confs if c.status == "RESOLVED")
        invalidated_confs = sum(
            1
            for c in confs
            if (c.status == "NEEDS_REVIEW" and c.id in invalidated_ids["CONFLICT"])
            or (
                c.status in ("CONFIRMED", "DISMISSED", "RESOLVED")
                and (
                    (req_map.get(c.requirement_a_id) and req_map[c.requirement_a_id].provenance_status == "SOURCE_CHANGED")
                    or (req_map.get(c.requirement_b_id) and req_map[c.requirement_b_id].provenance_status == "SOURCE_CHANGED")
                )
            )
        )
        outstanding_prov_issues = sum(
            1 for r in reqs if r.provenance_status in ("UNVERIFIED", "SOURCE_NOT_FOUND", "SOURCE_CHANGED")
        )

        important_dates: List[Dict[str, Any]] = []
        for r in reqs:
            if r.primary_category == "DATE":
                doc_obj = doc_map.get(r.source_document_id)
                val = r.period_or_validity or (
                    f"{r.numeric_value} {r.unit or ''}".strip() if r.numeric_value else r.normalized_statement[:120]
                )
                if r.provenance_status == "SOURCE_CHANGED":
                    v_status = "SOURCE_CHANGED"
                elif r.review_status == "CONFIRMED" and r.provenance_status == "VERIFIED":
                    v_status = "VERIFIED"
                else:
                    v_status = "EXTRACTED_UNVERIFIED"
                important_dates.append(
                    {
                        "label": r.requirement_code,
                        "extracted_value": val,
                        "source_document_id": r.source_document_id,
                        "source_document_name": doc_obj.original_filename if doc_obj else "Unknown document",
                        "source_page_number": r.source_page_number,
                        "verification_status": v_status,
                    }
                )

        d4_reasons: List[str] = []
        d4_warnings: List[str] = []
        if failed_docs > 0 or confirmed_confs > 0:
            d4_status = "BLOCKED"
            if failed_docs > 0:
                d4_reasons.append(f"{failed_docs} document processing failure(s) remain unresolved.")
            if confirmed_confs > 0:
                d4_reasons.append(f"{confirmed_confs} confirmed cross-document conflict(s) require resolution.")
        elif awaiting_confs > 0 or invalidated_confs > 0 or outstanding_prov_issues > 0:
            d4_status = "REQUIRES_ATTENTION"
            if awaiting_confs > 0:
                d4_reasons.append(f"{awaiting_confs} conflict(s) await human review.")
            if invalidated_confs > 0:
                d4_reasons.append(f"{invalidated_confs} conflict(s) invalidated by source changes.")
            if outstanding_prov_issues > 0:
                d4_warnings.append(f"{outstanding_prov_issues} requirement(s) have unverified or changed provenance.")
        elif total_confs == 0 and total_reqs == 0:
            d4_status = "NOT_STARTED"
            d4_reasons.append("No requirements or conflicts have been analyzed yet.")
        else:
            d4_status = "COMPLETE"

        if not important_dates:
            d4_warnings.append("Important tender dates: NOT_AVAILABLE in verified/extracted DATE requirements.")

        dim4 = {
            "dimension": "CONFLICT_AND_MILESTONES",
            "label": "Conflict and Milestone Status",
            "status": d4_status,
            "completion_pct": None,
            "counts": {
                "total_conflicts": total_confs,
                "awaiting_review_conflicts": awaiting_confs,
                "confirmed_conflicts": confirmed_confs,
                "dismissed_conflicts": dismissed_confs,
                "resolved_conflicts": resolved_confs,
                "invalidated_conflicts": invalidated_confs,
                "outstanding_processing_failures": failed_docs,
                "outstanding_provenance_issues": outstanding_prov_issues,
            },
            "incomplete_reasons": d4_reasons,
            "warnings": d4_warnings,
        }

        # ==================================================================
        # Overall Operational Status (NO composite percentage or score)
        # ==================================================================
        statuses = [d1_status, d2_status, d3_status, d4_status]
        if "BLOCKED" in statuses:
            overall_status = "BLOCKED"
        elif "REQUIRES_ATTENTION" in statuses:
            overall_status = "REQUIRES_ATTENTION"
        elif all(s in ("NOT_STARTED", "NOT_APPLICABLE") for s in statuses):
            overall_status = "NOT_STARTED"
        elif (
            d1_status == "COMPLETE"
            and d2_status == "COMPLETE"
            and d3_status in ("COMPLETE", "NOT_APPLICABLE")
            and d4_status == "COMPLETE"
        ):
            overall_status = "READY_FOR_REVIEW"
        else:
            overall_status = "IN_PROGRESS"

        # ==================================================================
        # Actionable Checklist Derived Strictly from Real Records
        # ==================================================================
        checklist: List[Dict[str, Any]] = []
        if awaiting_docs > 0:
            checklist.append({
                "key": "process_uploaded_docs",
                "title": f"Process {awaiting_docs} uploaded tender document(s)",
                "target_tab": "documents",
                "severity": "ACTION_REQUIRED",
            })
        if failed_docs > 0:
            checklist.append({
                "key": "retry_failed_docs",
                "title": f"Retry {failed_docs} failed document extraction(s)",
                "target_tab": "documents",
                "severity": "BLOCKER",
            })
        if invalidated_reqs > 0:
            checklist.append({
                "key": "review_invalidated_reqs",
                "title": f"Re-review {invalidated_reqs} source-invalidated requirement(s)",
                "target_tab": "review",
                "severity": "BLOCKER",
            })
        if awaiting_reqs > 0:
            checklist.append({
                "key": "review_outstanding_reqs",
                "title": f"Review {awaiting_reqs} pending extracted requirement(s)",
                "target_tab": "review",
                "severity": "ACTION_REQUIRED",
            })
        if awaiting_confs > 0 or confirmed_confs > 0:
            checklist.append({
                "key": "resolve_conflicts",
                "title": f"Review/resolve {awaiting_confs + confirmed_confs} cross-document conflict(s)",
                "target_tab": "conflicts",
                "severity": "BLOCKER" if confirmed_confs > 0 else "ACTION_REQUIRED",
            })
        if suggested_ev > 0 or needs_review_ev > 0:
            checklist.append({
                "key": "confirm_evidence",
                "title": f"Review {suggested_ev + needs_review_ev} expected evidence mapping(s)",
                "target_tab": "evidence",
                "severity": "ACTION_REQUIRED",
            })
        unverified_dates = sum(1 for d in important_dates if d["verification_status"] != "VERIFIED")
        if unverified_dates > 0:
            checklist.append({
                "key": "verify_dates",
                "title": f"Verify {unverified_dates} extracted important tender date(s)",
                "target_tab": "requirements",
                "severity": "INFO",
            })

        return {
            "tender_id": tender_id,
            "assessed_at": datetime.now(timezone.utc),
            "rules_version": RULES_VERSION,
            "label": "Tender Intelligence Readiness",
            "overall_status": overall_status,
            "extraction_completeness": dim1,
            "requirement_review": dim2,
            "evidence_coverage": dim3,
            "conflict_and_milestones": dim4,
            "important_dates": important_dates,
            "checklist": checklist,
        }
