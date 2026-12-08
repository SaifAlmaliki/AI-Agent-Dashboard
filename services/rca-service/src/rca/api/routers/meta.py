from fastapi import APIRouter

from rca import __version__
from rca.api.deps import RuntimeDep
from rca.api.schemas import Meta

router = APIRouter()


@router.get("/meta")
async def meta(runtime: RuntimeDep) -> Meta:
    return Meta(
        source_mode=runtime.settings.TWIN_SOURCE_MODE,
        overview_stackers=runtime.stackers_in(runtime.overview_scope),
        rca_stackers=runtime.stackers_in(runtime.rca_scope),
        freshness_s=runtime.settings.FRESHNESS_S,
        version=__version__,
        now=runtime.clock.now(),
        detect_last_seen=runtime.plant.consumer.detect_last_seen,
    )
