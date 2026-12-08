"""Reading back what a test wrote into a derived store (stacker 7), comparing runs."""

from datetime import timedelta

from tests.fixtures.stacker_events import at, packml

from rca.core.clock import SourceClock
from rca.core.models import BusEvent, Incident
from rca.core.template import Scope
from rca.detect.pipeline import DerivedChanges, DetectPipeline
from rca.ingest.derived_memory import InMemoryDerivedStore
from rca.workers.detect_replay import catch_up, store_changes

FAR = timedelta(days=100)
LATER = at(100_000)


def unstamped(incidents: list[Incident]) -> list[dict]:
    return [i.model_dump(exclude={"created_at", "updated_at"}) for i in incidents]


async def all_incidents(derived: InMemoryDerivedStore) -> list[Incident]:
    return await derived.incidents(7, None, at(-1_000_000), at(1_000_000), 100)


async def row_counts(derived: InMemoryDerivedStore) -> tuple[int, int, int]:
    start, end = at(-FAR.total_seconds()), at(FAR.total_seconds())
    return (
        len(await derived.stops(7, start, end, True, 10_000)),
        len(await derived.incidents(7, None, start, end, 10_000)),
        len(await derived.anomalies(7, start, end, 10_000)),
    )


async def snapshot(derived: InMemoryDerivedStore, before=None) -> dict[str, list]:
    """Every stop, incident (without row stamps) and anomaly that started before `before`,
    oldest first, so two runs can be compared field by field."""
    start, end = at(-1_000_000), before or at(1_000_000)
    stops = await derived.stops(7, start, end, True, 10_000)
    incidents = [i for i in await all_incidents(derived) if i.started_at < end]
    anomalies = await derived.anomalies(7, start, end, 10_000)
    return {
        "stops": [s.model_dump() for s in sorted(stops, key=lambda s: s.started_at)],
        "incidents": unstamped(sorted(incidents, key=lambda i: i.started_at)),
        "anomalies": [
            a.model_dump() for a in sorted(anomalies, key=lambda a: (a.started_at, str(a.id)))
        ],
    }


def stop_events(count: int, every: float = 100.0, length: float = 45.0) -> list[BusEvent]:
    events: list[BusEvent] = [packml(6, -100)]
    for k in range(count):
        events += [packml(2, every * k), packml(6, every * k + length)]
    return events


def new_pipeline(template) -> DetectPipeline:
    return DetectPipeline(template, SourceClock("replay"), 300, Scope.parse("stacking:7"))


async def run_catch_up(template, store, derived, write=None, now=LATER) -> int:
    async def default_write(changes: DerivedChanges) -> None:
        await store_changes(derived, changes)

    pipeline = new_pipeline(template)
    result = await catch_up(
        pipeline, store, derived, pipeline.stackers, now, write or default_write
    )
    return result.events


def fail_once(monkeypatch, target, name: str, on_call: int = 3):
    real = getattr(target, name)
    calls = []

    def flaky(*args):
        calls.append(args)
        if len(calls) == on_call:
            raise ValueError("bad event")
        return real(*args)

    monkeypatch.setattr(target, name, flaky)
