import asyncio
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from rca.api.deps import RuntimeDep, require
from rca.api.schemas import DismissRequest, IncidentDetail
from rca.api.windows import Hours, StackerFilter, resolve_window
from rca.core.app_model import query_alias
from rca.core.auth import Principal
from rca.core.errors import Conflict, NotFound
from rca.core.models import Incident, IncidentEvent, IncidentStatus
from rca.core.permissions import Permission
from rca.detect.timeline import build_timeline, timeline_window
from rca.ingest.derived import AlreadyDismissed, IncidentNotFound
from rca.ingest.hub import to_stream_message

router = APIRouter(tags=["plant"], dependencies=[Depends(require(Permission.INCIDENTS_READ))])

DETAIL_ANOMALY_LIMIT = 1000
DETAIL_ALARM_LIMIT = 5000
NOT_FOUND = {404: {"description": "No such incident"}}
INCIDENT_NOT_FOUND = "incident not found"


@router.get("/incidents")
async def list_incidents(
    runtime: RuntimeDep,
    stacker: StackerFilter = None,
    status: IncidentStatus | None = None,
    hours: Hours = 168,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[Incident]:
    start, end = resolve_window(runtime, hours)
    return await runtime.plant.derived.incidents(stacker, status, start, end, limit)


@router.get("/incidents/{id}", responses=NOT_FOUND)
async def get_incident(
    id: UUID,
    runtime: RuntimeDep,
    show_ignored: Annotated[
        bool, query_alias("show_ignored", description="Include alarms the template ignores")
    ] = False,
    show_info: Annotated[bool, query_alias("show_info", description="Include info alarms")] = False,
) -> IncidentDetail:
    plant = runtime.plant
    incident = await plant.derived.get_incident(id)
    if incident is None:
        raise NotFound(INCIDENT_NOT_FOUND, code="incident_not_found")
    now = runtime.clock.now()
    start, end = timeline_window(incident, now)
    stacker = incident.stacker
    path = runtime.stacker_path(stacker)
    packml = runtime.template.packml
    retention = timedelta(days=runtime.settings.RETENTION_DAYS)  # older state is gone anyway
    # Independent reads, each on its own connection. Alarms and anomalies are read oldest first and
    # one row past the cap, so a cut loses the end of a long window, never its lead-up, and is
    # noticed. The PackML state and mode tags change rarely: all of their points are read, so the
    # lane always ends on the true last state.
    (
        stops,
        anomalies,
        packml_points,
        packml_before,
        mode_before,
        modes,
        alarms,
    ) = await asyncio.gather(
        plant.derived.stops_for_incident(id),
        plant.derived.anomalies(stacker, start, end, DETAIL_ANOMALY_LIMIT + 1, oldest_first=True),
        plant.store.points(path, [packml.state_tag, packml.mode_tag], start, end, limit=None),
        plant.store.latest_point_before(path, packml.state_tag, start, retention),
        plant.store.latest_point_before(path, packml.mode_tag, start, retention),
        plant.store.modes(stacker, start, end),
        plant.store.alarms(stacker, start, end, None, DETAIL_ALARM_LIMIT + 1, oldest_first=True),
    )
    truncated = len(anomalies) > DETAIL_ANOMALY_LIMIT or len(alarms) > DETAIL_ALARM_LIMIT
    anomalies, alarms = anomalies[:DETAIL_ANOMALY_LIMIT], alarms[:DETAIL_ALARM_LIMIT]
    window_start, window_end, timeline = build_timeline(
        incident,
        stops,
        anomalies,
        packml_points,
        modes,
        alarms,
        runtime.template,
        now,
        show_ignored=show_ignored,
        show_info=show_info,
        packml_before=packml_before,
        packml_mode_before=mode_before,
    )
    return IncidentDetail(
        incident=incident,
        stops=stops,
        anomalies=anomalies,
        timeline=timeline,
        window_start=window_start,
        window_end=window_end,
        truncated=truncated,
    )


@router.post(
    "/incidents/{id}/dismiss",
    responses={**NOT_FOUND, 409: {"description": "Already dismissed"}},
)
async def dismiss_incident(
    id: UUID,
    body: DismissRequest,
    runtime: RuntimeDep,
    principal: Annotated[Principal, Depends(require(Permission.INCIDENTS_DISMISS))],
) -> Incident:
    """The API's only write. rca-detect keeps a dismissal when it updates the incident."""
    try:
        incident = await runtime.plant.derived.dismiss(
            id, principal.name, principal.sub, body.reason, datetime.now(UTC)
        )
    except IncidentNotFound:
        raise NotFound(INCIDENT_NOT_FOUND, code="incident_not_found") from None
    except AlreadyDismissed:
        raise Conflict("incident is already dismissed", code="incident_already_dismissed") from None
    event = IncidentEvent(asset_path=runtime.stacker_path(incident.stacker), item=incident)
    runtime.hub.broadcast(to_stream_message(event))
    return incident
