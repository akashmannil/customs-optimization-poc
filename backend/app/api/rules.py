"""The rules console: versions, proposals, ingestion, activation, model guidance.

Everything here is an admin/dev surface. It is deliberately explicit about the
state a rule is in — proposed, approved, applied — because "which rules are
actually in force, and since when" is the question this whole layer exists to
answer.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from ..config import settings
from ..models import (
    GuidanceIn,
    GuidancePatch,
    RuleActivateIn,
    RuleChangeIn,
    RuleIngestIn,
    RuleReviewIn,
    RuleVersionIn,
)
from ..rules_admin import guidance as guidance_store
from ..rules_admin import ingest as ingest_service
from ..rules_admin import registry
from ..rules_admin.ingest import RemoteFetchDisabled
from ..rules_admin.schemas import PAYLOADS

router = APIRouter(prefix="/api/rules", tags=["rules"])

MAX_INGEST_BYTES = 20 * 1024 * 1024


# --------------------------------------------------------------------------- #
# Capabilities
# --------------------------------------------------------------------------- #
@router.get("/config")
async def rules_config():
    """What this deployment will let the rule layer do — surfaced so the UI can
    explain *why* a control is unavailable instead of just disabling it."""
    return {
        "llm_provider": settings.llm_provider,
        "llm_model": settings.llm_model,
        "local_first": settings.llm_provider in ("mock", "ollama"),
        "allow_remote_rule_fetch": settings.allow_remote_rule_fetch,
        "fetch_allowlist": list(settings.fetch_allowlist),
        "max_source_chars": settings.rule_ingest_max_chars,
        "targets": sorted(PAYLOADS),
    }


# --------------------------------------------------------------------------- #
# Versions
# --------------------------------------------------------------------------- #
@router.get("/versions")
async def list_versions(
    status: str | None = Query(default=None),
    jurisdiction: str | None = Query(default=None),
):
    return await registry.list_versions(status, jurisdiction)


@router.post("/versions")
async def create_version(body: RuleVersionIn):
    try:
        return await registry.create_version(body.model_dump())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/versions/{version_id}")
async def get_version(version_id: int):
    version = await registry.get_version(version_id)
    if not version:
        raise HTTPException(status_code=404, detail="Rule version not found.")
    return version


@router.post("/versions/{version_id}/changes")
async def add_change(version_id: int, body: RuleChangeIn):
    """Add a change by hand. Goes through exactly the same validation, grounding
    and approval path as a model-proposed one — an admin-authored rule is not
    more trusted, just differently sourced."""
    version = await registry.get_version(version_id)
    if not version:
        raise HTTPException(status_code=404, detail="Rule version not found.")
    if version["status"] in ("active", "superseded"):
        raise HTTPException(
            status_code=409,
            detail="This version is already in force. Create a new version for "
                   "further changes rather than editing history.",
        )
    return await registry.add_change(
        version_id, body.target, body.payload, body.operation,
        body.rationale, body.source_excerpt,
    )


@router.post("/changes/{change_id}/review")
async def review_change(change_id: int, body: RuleReviewIn):
    try:
        change = await registry.review_change(
            change_id, body.decision, body.review_notes, body.reviewed_by, body.payload
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not change:
        raise HTTPException(status_code=404, detail="Rule change not found.")
    return change


@router.post("/versions/{version_id}/activate")
async def activate_version(version_id: int, body: RuleActivateIn):
    """Write a version's approved changes into the rate tables.

    All or nothing: a half-applied tariff edition is worse than an unapplied one.
    """
    try:
        return await registry.activate_version(version_id, body.activated_by, body.change_ids)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/versions/{version_id}/rollback")
async def rollback_version(version_id: int):
    """Undo an activation: delete the rows it inserted, re-open the rows it closed."""
    try:
        return await registry.rollback_version(version_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/timeline")
async def timeline(jurisdiction: str | None = Query(default=None)):
    return await registry.timeline(jurisdiction)


@router.get("/diff")
async def diff(
    jurisdiction: str = Query(...),
    left: date = Query(..., description="Earlier costing date."),
    right: date = Query(..., description="Later costing date."),
):
    """What a costing on `right` sees that a costing on `left` did not — the
    question a broker actually asks when a new edition lands."""
    return await registry.diff_between(jurisdiction, left, right)


# --------------------------------------------------------------------------- #
# Ingestion
# --------------------------------------------------------------------------- #
@router.get("/ingestions")
async def list_ingestions(limit: int = Query(default=50, le=200)):
    return await ingest_service.list_ingestions(limit)


@router.get("/ingestions/{ingestion_id}")
async def get_ingestion(ingestion_id: int):
    row = await ingest_service.get_ingestion(ingestion_id)
    if not row:
        raise HTTPException(status_code=404, detail="Ingestion not found.")
    return row


@router.post("/ingest")
async def ingest_text(body: RuleIngestIn):
    """Read a customs instrument from pasted text or (opt-in) a URL fetch."""
    if not body.text and not body.url:
        raise HTTPException(
            status_code=400, detail="Provide either `text` or `url`."
        )
    text, source_kind, source_ref = body.text, "paste", None
    if body.url:
        try:
            text = await ingest_service.fetch_url(body.url)
        except RemoteFetchDisabled as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502, detail=f"Could not fetch the rule source: {exc}"
            ) from exc
        source_kind, source_ref = "url", body.url
    try:
        return await ingest_service.ingest(
            title=body.title, text=text or "", source_kind=source_kind,
            source_ref=source_ref, jurisdiction=body.jurisdiction_iso,
            created_by=body.created_by, version_label=body.version_label,
            effective_from=body.effective_from,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/ingest/upload")
async def ingest_file(
    file: UploadFile = File(...),
    title: str = Form(default=""),
    jurisdiction_iso: str | None = Form(default=None),
    created_by: str = Form(default="admin"),
):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file.")
    if len(data) > MAX_INGEST_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {MAX_INGEST_BYTES // (1024 * 1024)} MB limit.",
        )
    try:
        return await ingest_service.ingest_upload(
            title=title or (file.filename or "rule source"),
            filename=file.filename or "upload",
            content_type=file.content_type, data=data,
            jurisdiction=jurisdiction_iso, created_by=created_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --------------------------------------------------------------------------- #
# Model guidance
# --------------------------------------------------------------------------- #
guidance_router = APIRouter(prefix="/api/guidance", tags=["guidance"])


@guidance_router.get("")
async def list_guidance(
    scope: str | None = Query(default=None),
    jurisdiction: str | None = Query(default=None),
    active_only: bool = Query(default=False),
):
    return await guidance_store.list_guidance(scope, jurisdiction, active_only)


@guidance_router.get("/preview")
async def preview_guidance(
    scope: str = Query(default="explain"),
    jurisdiction: str | None = Query(default=None),
):
    """Exactly what gets appended to the model's system prompt for this task.

    Steering you cannot read is steering you cannot debug, so the assembled
    fragment is visible rather than implied.
    """
    return {
        "scope": scope,
        "jurisdiction": jurisdiction,
        "prompt_fragment": await guidance_store.for_prompt(scope, jurisdiction),
    }


@guidance_router.post("")
async def create_guidance(body: GuidanceIn):
    return await guidance_store.create_guidance(body.model_dump())


@guidance_router.patch("/{guidance_id}")
async def update_guidance(guidance_id: int, body: GuidancePatch):
    row = await guidance_store.update_guidance(guidance_id, body.model_dump(exclude_unset=True))
    if not row:
        raise HTTPException(status_code=404, detail="Guidance entry not found.")
    return row


@guidance_router.delete("/{guidance_id}")
async def delete_guidance(guidance_id: int):
    if not await guidance_store.delete_guidance(guidance_id):
        raise HTTPException(status_code=404, detail="Guidance entry not found.")
    return {"deleted": guidance_id}
