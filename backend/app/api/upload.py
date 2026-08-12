"""Stage 1 — upload, then run the pipeline."""
from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile

from ..pipeline import ingest_document, optimize_product

router = APIRouter(prefix="/api", tags=["ingest"])

# The pipeline parses in-request (acceptable for a localhost POC); cap uploads so
# a huge file can't stall the server. Move to background ingestion to lift this.
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@router.post("/upload")
async def upload(file: UploadFile = File(...), optimize: bool = True):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB upload limit.",
        )
    result = await ingest_document(file.filename or "upload", file.content_type, data)
    product = result["product"]
    recommendations = []
    if optimize and product:
        recommendations = await optimize_product(product["id"])
    return {
        "document_id": result["document_id"],
        "product": product,
        "extracted_fields": result["extracted_fields"],
        # Decisions ingestion made on the operator's behalf — a rejected tariff
        # item, an assumed destination. Correct decisions, but not silent ones.
        "notes": result.get("notes") or [],
        "recommendations": recommendations,
    }
