import hashlib
import logging
import os
from pathlib import Path
from typing import Optional, Tuple
from uuid import UUID

import pymupdf
from fastapi import HTTPException, UploadFile, status

from app.core.config import settings
from app.services.tender_upload_service import (
    CHUNK_SIZE_BYTES,
    PDF_MAGIC_PREFIX,
    cleanup_stored_file,
    sanitize_pdf_filename,
)

logger = logging.getLogger(__name__)

ALLOWED_BIDDER_DOCUMENT_CATEGORIES = {
    "COMPANY_REGISTRATION",
    "GST_CERTIFICATE",
    "PAN_CARD",
    "UDYAM_MSME",
    "FINANCIAL_STATEMENT",
    "TURNOVER_CERTIFICATE",
    "CA_CERTIFICATE",
    "EXPERIENCE_CERTIFICATE",
    "PURCHASE_ORDER",
    "WORK_COMPLETION",
    "TECHNICAL_SPEC_SHEET",
    "OEM_AUTHORIZATION",
    "BANK_SOLVENCY",
    "EMD_PROOF",
    "POWER_OF_ATTORNEY",
    "DECLARATION",
    "OTHER",
}


def validate_bidder_document_category(category: str) -> str:
    """Validate and normalize bidder document category."""
    cleaned = (category or "OTHER").strip().upper()
    if cleaned not in ALLOWED_BIDDER_DOCUMENT_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid document_category '{category}'. Allowed: {sorted(ALLOWED_BIDDER_DOCUMENT_CATEGORIES)}.",
        )
    return cleaned


def resolve_bidder_storage_path(
    bidder_organization_id: UUID,
    bid_submission_id: UUID,
    document_id: UUID,
) -> Tuple[Path, str]:
    """Build and verify a tenant-partitioned, UUID-named storage path and relative key inside UPLOAD_DIR."""
    upload_root = Path(settings.UPLOAD_DIR).resolve()
    rel_key = f"{bidder_organization_id}/submissions/{bid_submission_id}/{document_id}.pdf"
    target_path = (upload_root / rel_key).resolve()

    if not target_path.is_relative_to(upload_root):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Resolved storage path escaped upload root.",
        )

    target_path.parent.mkdir(parents=True, exist_ok=True)
    return target_path, rel_key


def resolve_storage_key_to_path(storage_key: str) -> Path:
    """Safely resolve a stored relative storage_key inside UPLOAD_DIR."""
    upload_root = Path(settings.UPLOAD_DIR).resolve()
    resolved = (upload_root / storage_key).resolve()
    if not resolved.is_relative_to(upload_root):
        raise ValueError("Storage key escaped configured upload root.")
    return resolved


async def stream_validate_and_store_bidder_pdf(
    upload_file: UploadFile,
    dest_path: Path,
    max_bytes: Optional[int] = None,
) -> Tuple[int, str, int]:
    """
    Stream upload to a temp file, enforce size & PDF magic bytes, compute SHA-256,
    validate PDF structure/non-encryption/page count, and atomically move into place.
    """
    limit = max_bytes if max_bytes is not None else (settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024)
    tmp_path = dest_path.with_suffix(".pdf.tmp")
    hasher = hashlib.sha256()
    total_bytes = 0
    first_chunk_checked = False

    try:
        with open(tmp_path, "wb") as out_f:
            while True:
                chunk = await upload_file.read(CHUNK_SIZE_BYTES)
                if not chunk:
                    break
                if not first_chunk_checked:
                    first_chunk_checked = True
                    if not chunk.startswith(PDF_MAGIC_PREFIX):
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Invalid file signature: only PDF files are accepted.",
                        )
                total_bytes += len(chunk)
                if total_bytes > limit:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Uploaded file exceeds maximum allowed size of {limit} bytes.",
                    )
                hasher.update(chunk)
                out_f.write(chunk)

        if total_bytes == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded PDF file is empty.",
            )

        sha256_hex = hasher.hexdigest()

        try:
            doc = pymupdf.open(str(tmp_path))
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is corrupt or not a valid PDF document.",
            )

        try:
            if doc.is_encrypted:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Encrypted or password-protected PDFs are not supported.",
                )
            page_count = len(doc)
            if page_count <= 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="PDF must contain at least one page.",
                )
        finally:
            doc.close()

        os.replace(tmp_path, dest_path)
        return total_bytes, sha256_hex, page_count
    except HTTPException:
        cleanup_stored_file(tmp_path)
        cleanup_stored_file(dest_path)
        raise
    except Exception as exc:
        cleanup_stored_file(tmp_path)
        cleanup_stored_file(dest_path)
        logger.exception(f"Unexpected error storing bidder PDF: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to store uploaded PDF.",
        )
