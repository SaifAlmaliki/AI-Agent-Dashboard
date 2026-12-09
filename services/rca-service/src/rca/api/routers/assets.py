from fastapi import APIRouter, Depends

from rca.api.deps import RuntimeDep, require
from rca.api.schemas import AssetOverview, StackerDetail, StackerSummary, StationSummary
from rca.core.errors import NotFound
from rca.core.permissions import Permission
from rca.ingest.store import under_prefix

router = APIRouter(tags=["plant"], dependencies=[Depends(require(Permission.PLANT_READ))])


@router.get("/assets")
async def list_assets(runtime: RuntimeDep) -> AssetOverview:
    states = {state.stacker: state for state in runtime.plant.tracker.snapshot()}
    return AssetOverview(
        area_code=runtime.template.area_code,
        area_name=runtime.template.area_name,
        stackers=[
            StackerSummary(
                number=n,
                path=runtime.stacker_path(n),
                in_rca_scope=runtime.rca_scope.matches(n),
                state=states[n],
            )
            for n in runtime.stackers_in(runtime.overview_scope)
        ],
    )


@router.get("/assets/{stacker}", responses={404: {"description": "Stacker not in RCA scope"}})
async def get_stacker(stacker: int, runtime: RuntimeDep) -> StackerDetail:
    if stacker not in runtime.stackers_in(runtime.rca_scope):
        raise NotFound("stacker is not in the RCA scope", code="out_of_scope")
    path = runtime.stacker_path(stacker)
    tags = await runtime.plant.store.list_tags(path)
    stations = []
    for rule in runtime.template.stations:
        station_path = f"{path}/{rule.code}"
        station_tags = [t for t in tags if under_prefix(t.asset_path, station_path)]
        if station_tags:
            stations.append(
                StationSummary(code=rule.code, name=rule.name, path=station_path, tags=station_tags)
            )
    state = next(s for s in runtime.plant.tracker.snapshot() if s.stacker == stacker)
    return StackerDetail(number=stacker, path=path, state=state, stations=stations)
