from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from rca.api.deps import RuntimeDep, require
from rca.core.permissions import Permission
from rca.ingest.store import TagInfo

router = APIRouter(dependencies=[Depends(require(Permission.PLANT_READ))])


def clean_asset(asset: str) -> str:
    cleaned = asset.strip().strip("/")
    if not cleaned:
        raise HTTPException(422, detail="asset must not be empty")
    return cleaned


@router.get("/tags")
async def list_tags(
    runtime: RuntimeDep,
    asset: Annotated[str, Query(min_length=1, description="Asset path prefix")],
) -> list[TagInfo]:
    return await runtime.plant.store.list_tags(clean_asset(asset))
