from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import structlog
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from rca import __version__
from rca.api.deps import PrincipalSource, Runtime
from rca.api.routers import (
    alarms,
    anomalies,
    assets,
    health,
    incidents,
    meta,
    series,
    stops,
    stream,
    tags,
)
from rca.core.clock import SourceClock
from rca.core.db import create_engine
from rca.core.errors import install_error_handlers
from rca.core.logging import configure_logging
from rca.core.models import BusMessage, StackerState
from rca.core.settings import Settings, get_settings
from rca.core.template import Scope, StackerTemplate, load_template
from rca.detect.state import StateTracker
from rca.domains.agents import router as agents_router
from rca.domains.auth import router as auth_router
from rca.domains.auth.service import AuthPrincipalSource
from rca.domains.browsers import router as browsers_router
from rca.domains.dashboards import router as dashboards_router
from rca.domains.jobs.dispatcher import dispatcher_for
from rca.domains.jobs.service import JobsService
from rca.domains.messages import router as messages_router
from rca.domains.schedules import router as schedules_router
from rca.domains.tasks import router as tasks_router
from rca.domains.usage import router as usage_router
from rca.domains.users import router as users_router
from rca.domains.widgets import router as widgets_router
from rca.ingest.bus import bus_subscribe
from rca.ingest.derived import DerivedStore
from rca.ingest.derived_timescale import TimescaleDerivedStore
from rca.ingest.hub import StreamHub
from rca.ingest.store import TimeSeriesStore
from rca.ingest.timescale import TimescaleStore
from rca.workers.bus_consumer import BusConsumer, StatusCallback

log = structlog.get_logger()


async def _warm(runtime: Runtime) -> list[StackerState]:
    """Merge the store's latest state inputs into the tracker and the source clock, so a restart
    or a bus outage does not leave stackers 'unconfirmed'. Raises if the store does not answer;
    returns the states that changed."""
    inputs = {}
    for number in range(1, runtime.template.stacker_count + 1):
        inputs[number] = await runtime.plant.store.latest_state_inputs(number)
    for state in inputs.values():
        if state.last_seen is not None:
            runtime.clock.observe(state.last_seen)
    changed: list[StackerState] = []
    for number, state in inputs.items():
        changed.extend(runtime.plant.tracker.warm(number, state))
    return changed


def create_app(
    settings: Settings | None = None,
    *,
    store: TimeSeriesStore | None = None,
    derived: DerivedStore | None = None,
    bus_source: AsyncIterator[BusMessage] | None = None,
    template: StackerTemplate | None = None,
    engine: AsyncEngine | None = None,
    principals: PrincipalSource | None = None,
) -> FastAPI:
    """Build the API. Tests inject an `InMemoryStore`, an `InMemoryDerivedStore` and a fake async
    iterator as `bus_source`; by default the stores are TimescaleDB at RCA_DATABASE_URL and events
    come from the bus. One engine serves the whole app: the one passed in, or one created here
    (not when both stores are injected, as in the unit tests). With TWIN_ENABLED false there are
    no plant stores, tracker, bus consumer or plant routes. `principals` resolves session and run
    bearers; by default the auth domain's `AuthPrincipalSource` on the engine."""
    settings = settings or get_settings()
    configure_logging(settings.LOG_LEVEL)
    template = template or load_template(Path(settings.TEMPLATE_PATH))
    twin = settings.TWIN_ENABLED

    owns_engine = engine is None and (not twin or store is None or derived is None)
    if owns_engine:
        engine = create_engine(settings.RCA_DATABASE_URL)

    clock = SourceClock(settings.TWIN_SOURCE_MODE)
    hub = StreamHub()
    tracker: StateTracker | None = None
    consumer: BusConsumer | None = None
    if twin:
        if store is None:
            store = TimescaleStore(engine, template)
        if derived is None:
            derived = TimescaleDerivedStore(engine)
        tracker = StateTracker(template, settings.FRESHNESS_S, clock)
        if bus_source is None:

            def source(on_status: StatusCallback) -> AsyncIterator[BusMessage]:
                return bus_subscribe(settings, on_status=on_status)
        else:

            def source(_on_status: StatusCallback) -> AsyncIterator[BusMessage]:
                return bus_source

        async def warm() -> list[StackerState]:
            return await _warm(runtime)

        consumer = BusConsumer(source, tracker, hub, warm=warm, reports_status=bus_source is None)
    else:
        store = derived = None

    runtime = Runtime(
        settings=settings,
        template=template,
        engine=engine,
        store=store,
        clock=clock,
        tracker=tracker,
        hub=hub,
        consumer=consumer,
        overview_scope=Scope.parse(settings.TWIN_OVERVIEW_SCOPE),
        rca_scope=Scope.parse(settings.TWIN_RCA_SCOPE),
        derived=derived,
        principals=principals or AuthPrincipalSource(engine),
        jobs=None if engine is None else JobsService(engine, dispatcher_for(settings), settings),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if consumer is not None:
            try:
                await _warm(runtime)
            except Exception as exc:
                log.error("warm_failed", error=repr(exc))
                consumer.request_warm()
            consumer.start()
        try:
            yield
        finally:
            if consumer is not None:
                await consumer.stop()
            if owns_engine:
                await engine.dispose()

    app = FastAPI(title="blyzk knowledge twin", version=__version__, lifespan=lifespan)
    install_error_handlers(app)
    app.state.runtime = runtime
    app.include_router(health.router, prefix="/v1")
    app.include_router(auth_router.router, prefix="/v1")
    app.include_router(users_router.router, prefix="/v1")
    app.include_router(dashboards_router.router, prefix="/v1")
    app.include_router(agents_router.router, prefix="/v1")
    app.include_router(browsers_router.router, prefix="/v1")
    app.include_router(messages_router.router, prefix="/v1")
    app.include_router(usage_router.router, prefix="/v1")
    app.include_router(tasks_router.router, prefix="/v1")
    app.include_router(widgets_router.router, prefix="/v1")
    app.include_router(schedules_router.router, prefix="/v1")
    if twin:
        app.include_router(stream.router, prefix="/v1")
        for router in (meta, assets, tags, series, alarms, stops, incidents, anomalies):
            app.include_router(router.router, prefix="/v1")
    return app


def __getattr__(name: str) -> Any:
    """`uvicorn rca.api.app:app` builds the app on first access, so importing this module (as
    the tests do) needs no environment variables."""
    if name == "app":
        global _app
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(name)


_app: FastAPI | None = None
