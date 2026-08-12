"""The what-if workbench: live scenario recomputation + finalize."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..models import FinalizeIn, WhatIfIn
from ..pipeline.whatif import finalize, what_if

router = APIRouter(prefix="/api/products", tags=["workbench"])


def _scenario(body: WhatIfIn) -> dict:
    return body.overrides.model_dump(exclude_none=True)


@router.post("/{product_id}/whatif")
async def whatif_endpoint(product_id: int, body: WhatIfIn):
    """Stateless: recompute every option under the given constraint overrides and
    the rules in force on `as_of`. Safe to call on each UI change — no writes, no
    LLM calls."""
    result = await what_if(
        product_id, _scenario(body), body.customer_share, body.levers, body.as_of,
    )
    if result is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    return result


@router.post("/{product_id}/finalize")
async def finalize_endpoint(product_id: int, body: FinalizeIn):
    """Lock in a chosen option: persist the scenario (and, for a reclassification
    or treatment claim, the new classification) to the product, write the
    finalized plan, and refresh recommendations. All figures are re-derived
    server-side."""
    result = await finalize(
        product_id, _scenario(body), body.customer_share, body.lever,
        body.to_hs, body.to_treatment, body.as_of,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Product not found or the selected option is not available "
                   "under this scenario.",
        )
    return result
