from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from rca import __version__
from rca.api.deps import RuntimeDep, require
from rca.api.schemas import Meta
from rca.core.permissions import Permission

router = APIRouter(tags=["plant"], dependencies=[Depends(require(Permission.PLANT_READ))])


@router.get("/meta")
async def meta(runtime: RuntimeDep) -> Meta:
    return Meta(
        source_mode=runtime.settings.TWIN_SOURCE_MODE,
        overview_stackers=runtime.stackers_in(runtime.overview_scope),
        rca_stackers=runtime.stackers_in(runtime.rca_scope),
        freshness_s=runtime.settings.FRESHNESS_S,
        version=__version__,
        now=runtime.clock.now(),
        server_now=datetime.now(UTC),
        detect_last_seen=runtime.plant.consumer.detect_last_seen,
    )
