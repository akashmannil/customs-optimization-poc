"""The what-if workbench: live scenario recomputation + finalize."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..models import FinalizeIn, WhatIfIn
from ..pipeline.whatif import finalize, what_if

router = APIRouter(prefix="/api/products", tags=["workbench"])


@router.post("/{product_id}/whatif")
async def whatif_endpoint(product_id: int, body: WhatIfIn):
    """Stateless: recompute every option under the given constraint overrides.
    Safe to call on each UI change — no writes, no LLM calls."""
    result = await what_if(
        product_id, body.overrides.model_dump(exclude_none=True),
        body.customer_share, body.levers,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    return result


@router.post("/{product_id}/finalize")
async def finalize_endpoint(product_id: int, body: FinalizeIn):
    """Lock in a chosen option: persist the scenario to the product, write the
    finalized plan (exportable artifact), and refresh recommendations. All
    figures are re-derived server-side."""
    result = await finalize(
        product_id, body.overrides.model_dump(exclude_none=True),
        body.customer_share, body.lever, body.to_hs,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Product not found or the selected option is not available "
                   "under this scenario.",
        )
    return result
