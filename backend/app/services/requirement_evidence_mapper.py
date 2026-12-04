import logging
import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple
from uuid import UUID

from app.models.submission import BidderExtractedEvidence
from app.models.tender import TenderRequirement
from app.services.embedding_service import StubEmbeddingProvider, get_embedding_service
from app.services.requirement_evidence_service import EVIDENCE_RULES

logger = logging.getLogger(__name__)

STRONG_MATCH_THRESHOLD = 0.65
POTENTIAL_MATCH_THRESHOLD = 0.35

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "shall", "must", "should", "have", "has", "had", "not", "all", "any", "per",
    "into", "upon", "such", "their", "been", "being", "will", "can", "may",
}

_CATEGORY_TO_EVIDENCE_TYPES: Dict[str, Set[str]] = {
    "FIN": {"AUDITED_FINANCIAL_STATEMENTS", "TURNOVER_CERTIFICATE", "EMD_PROOF", "BANK_GUARANTEE", "BANK_SOLVENCY"},
    "STAT": {"GST_CERTIFICATE", "PAN", "MSME_OR_UDYAM_CERTIFICATE", "COMPANY_REGISTRATION", "SELF_DECLARATION"},
    "EXP": {"WORK_ORDER", "COMPLETION_CERTIFICATE"},
    "TECH": {"TECHNICAL_DATASHEET", "OEM_AUTHORIZATION", "ISO_CERTIFICATE", "BIS_CERTIFICATE"},
    "ELIG": {"COMPANY_REGISTRATION", "OEM_AUTHORIZATION", "MSME_OR_UDYAM_CERTIFICATE", "SELF_DECLARATION"},
    "DOC": {"SELF_DECLARATION", "POWER_OF_ATTORNEY", "COMPANY_REGISTRATION"},
}

_CONFLICT_KEYS = ("gstin", "pan", "amount", "turnover", "annual_turnover", "iso", "registration_number", "valid_until")


def _tokenize(text: str) -> Set[str]:
    tokens = {w.lower() for w in re.findall(r"[a-zA-Z0-9_]{2,}", text or "")}
    return {t for t in tokens if t not in _STOPWORDS}


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def _infer_expected_evidence_types(req: TenderRequirement) -> Set[str]:
    text = " ".join(
        filter(
            None,
            [
                req.normalized_statement,
                req.expected_document_or_evidence,
                req.source_text,
            ],
        )
    ).lower()
    expected: Set[str] = set()
    for keywords, ev_type, _doc_name, _purpose in EVIDENCE_RULES:
        if any(kw in text for kw in keywords):
            expected.add(ev_type)
    if not expected and req.primary_category in _CATEGORY_TO_EVIDENCE_TYPES:
        expected.update(_CATEGORY_TO_EVIDENCE_TYPES[req.primary_category])
    return expected


def _build_requirement_text(req: TenderRequirement) -> str:
    return " ".join(
        filter(
            None,
            [
                req.requirement_code,
                req.primary_category,
                req.requirement_type,
                req.normalized_statement,
                req.expected_document_or_evidence,
            ],
        )
    )


def _build_evidence_text(ev: BidderExtractedEvidence) -> str:
    val_parts = [f"{k} {v}" for k, v in (ev.extracted_value_json or {}).items() if v is not None]
    return " ".join(
        filter(
            None,
            [
                ev.evidence_type,
                ev.claim_summary,
                ev.source_text,
                " ".join(val_parts),
            ],
        )
    )


def _detect_value_conflicts(candidates: List[Tuple[BidderExtractedEvidence, float, str, str]]) -> Set[UUID]:
    """Detect conflicting structured values among multiple candidate evidences for the same requirement."""
    if len(candidates) < 2:
        return set()
    conflicting_ids: Set[UUID] = set()
    for key in _CONFLICT_KEYS:
        seen_vals: Dict[str, List[UUID]] = {}
        for ev, _score, _method, _rat in candidates:
            vals = ev.extracted_value_json or {}
            if key in vals and vals[key] is not None and str(vals[key]).strip():
                norm_val = str(vals[key]).strip().lower()
                seen_vals.setdefault(norm_val, []).append(ev.id)
        if len(seen_vals) > 1:
            for ids in seen_vals.values():
                conflicting_ids.update(ids)
    return conflicting_ids


class RequirementEvidenceMapper:
    """Deterministic-first requirement-to-evidence mapper with explicit semantic fallback."""

    def __init__(
        self,
        *,
        embedding_service: Optional[Any] = None,
        strong_threshold: float = STRONG_MATCH_THRESHOLD,
        potential_threshold: float = POTENTIAL_MATCH_THRESHOLD,
        use_semantic: bool = True,
    ):
        self.embedding_service = embedding_service
        self.strong_threshold = strong_threshold
        self.potential_threshold = potential_threshold
        self.use_semantic = use_semantic

    async def compute_mappings(
        self,
        *,
        requirements: List[TenderRequirement],
        evidences: List[BidderExtractedEvidence],
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """
        Compute candidate RequirementEvidenceLink payloads for each requirement.
        Returns (link_payloads, semantic_fallback_used).
        """
        valid_evidences = [
            ev
            for ev in evidences
            if not ev.is_superseded
            and ev.extraction_status in ("EXTRACTED", "LOW_CONFIDENCE")
            and ev.source_quote_verified
        ]

        req_vectors: Optional[List[List[float]]] = None
        ev_vectors: Optional[List[List[float]]] = None
        semantic_available = False
        semantic_fallback_used = False

        if self.use_semantic and requirements and valid_evidences:
            try:
                emb_svc = self.embedding_service or get_embedding_service()
                if isinstance(getattr(emb_svc, "provider", None), StubEmbeddingProvider) and self.embedding_service is None:
                    raise RuntimeError("StubEmbeddingProvider is not a live semantic embedding provider.")
                req_texts = [_build_requirement_text(r) for r in requirements]
                ev_texts = [_build_evidence_text(e) for e in valid_evidences]
                req_vectors = await emb_svc.provider.embed_texts(req_texts)
                ev_vectors = await emb_svc.provider.embed_texts(ev_texts)
                if len(req_vectors) == len(requirements) and len(ev_vectors) == len(valid_evidences):
                    semantic_available = True
                else:
                    semantic_fallback_used = True
            except Exception as exc:
                logger.warning(f"Semantic embedding unavailable; using deterministic keyword fallback: {exc}")
                semantic_available = False
                semantic_fallback_used = True

        link_payloads: List[Dict[str, Any]] = []

        for r_idx, req in enumerate(requirements):
            expected_types = _infer_expected_evidence_types(req)
            req_tokens = _tokenize(_build_requirement_text(req))
            candidates: List[Tuple[BidderExtractedEvidence, float, str, str]] = []

            for e_idx, ev in enumerate(valid_evidences):
                ev_tokens = _tokenize(_build_evidence_text(ev))
                overlap = (len(req_tokens & ev_tokens) / max(1, len(req_tokens))) if req_tokens else 0.0
                type_match = ev.evidence_type in expected_types
                type_bonus = 0.35 if type_match else 0.0
                keyword_score = min(1.0, (0.65 * overlap) + type_bonus)

                if semantic_available and req_vectors is not None and ev_vectors is not None:
                    sem_sim = _cosine_similarity(req_vectors[r_idx], ev_vectors[e_idx])
                    combined_score = round(min(1.0, (0.50 * sem_sim) + (0.30 * overlap) + (0.20 if type_match else 0.0)), 4)
                    method = "SEMANTIC"
                    rationale = (
                        f"Semantic similarity {sem_sim:.2f}, keyword overlap {overlap:.2f}, "
                        f"evidence_type={ev.evidence_type} ({'aligned' if type_match else 'unaligned'})."
                    )
                else:
                    combined_score = round(keyword_score, 4)
                    method = "KEYWORD"
                    fallback_note = " (semantic provider unavailable; deterministic keyword fallback)" if semantic_fallback_used else ""
                    rationale = (
                        f"Deterministic keyword overlap {overlap:.2f}, "
                        f"evidence_type={ev.evidence_type} ({'aligned' if type_match else 'unaligned'}){fallback_note}."
                    )

                if combined_score >= self.potential_threshold:
                    candidates.append((ev, combined_score, method, rationale))

            candidates.sort(key=lambda item: item[1], reverse=True)

            if not candidates:
                link_payloads.append(
                    {
                        "tender_requirement_id": req.id,
                        "bidder_extracted_evidence_id": None,
                        "mapping_method": "KEYWORD",
                        "relevance_score": 0.0,
                        "mapping_status": "UNMATCHED",
                        "is_human_confirmed": False,
                        "matching_rationale": "No verified bidder evidence met minimum relevance threshold.",
                        "source_document_id": None,
                        "source_page_number": None,
                        "source_quote": None,
                        "source_quote_verified": False,
                        "requirement_updated_at_snapshot": req.updated_at,
                    }
                )
                continue

            conflicting_ids = _detect_value_conflicts(candidates)
            for ev, score, method, rationale in candidates:
                if ev.id in conflicting_ids:
                    m_status = "CONFLICTING"
                    full_rationale = f"{rationale} Conflicting structured values detected across candidate evidences."
                elif ev.extraction_status == "LOW_CONFIDENCE":
                    m_status = "NEEDS_REVIEW"
                    full_rationale = f"{rationale} Source evidence flagged LOW_CONFIDENCE ({ev.confidence:.2f})."
                elif score >= self.strong_threshold:
                    m_status = "MATCHED"
                    full_rationale = rationale
                else:
                    m_status = "POTENTIAL_MATCH"
                    full_rationale = rationale

                link_payloads.append(
                    {
                        "tender_requirement_id": req.id,
                        "bidder_extracted_evidence_id": ev.id,
                        "mapping_method": method,
                        "relevance_score": score,
                        "mapping_status": m_status,
                        "is_human_confirmed": False,
                        "matching_rationale": full_rationale,
                        "source_document_id": ev.bidder_document_id,
                        "source_page_number": ev.source_page_number,
                        "source_quote": ev.source_text,
                        "source_quote_verified": ev.source_quote_verified,
                        "requirement_updated_at_snapshot": req.updated_at,
                    }
                )

        return link_payloads, semantic_fallback_used
