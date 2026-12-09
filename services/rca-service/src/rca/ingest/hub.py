import asyncio
from collections import deque
from typing import Annotated, Literal, assert_never

from pydantic import BaseModel, ConfigDict, Field

from rca.core.app_model import AppModel
from rca.core.models import (
    AlarmEvent,
    Anomaly,
    AnomalyEvent,
    BusEvent,
    DerivedEvent,
    Incident,
    IncidentEvent,
    ModeEvent,
    StackerState,
    TagBatch,
    TagPoint,
)

QUEUE_MAX = 1000


class _Message(AppModel):
    # the `type` discriminator is always sent: make it required in the exported schema
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class HelloMessage(_Message):
    type: Literal["hello"] = "hello"
    source_mode: Literal["live", "replay"]
    states: list[StackerState]


class TagsMessage(_Message):
    type: Literal["tags"] = "tags"
    items: list[TagPoint]


class AlarmMessage(_Message):
    type: Literal["alarm"] = "alarm"
    item: AlarmEvent


class ModeMessage(_Message):
    type: Literal["mode"] = "mode"
    item: ModeEvent


class StateMessage(_Message):
    type: Literal["state"] = "state"
    item: StackerState


class IncidentMessage(_Message):
    type: Literal["incident"] = "incident"
    item: Incident


class AnomalyMessage(_Message):
    type: Literal["anomaly"] = "anomaly"
    item: Anomaly


class LaggedMessage(_Message):
    type: Literal["lagged"] = "lagged"
    dropped: int


StreamMessage = Annotated[
    HelloMessage
    | TagsMessage
    | AlarmMessage
    | ModeMessage
    | StateMessage
    | IncidentMessage
    | AnomalyMessage
    | LaggedMessage,
    Field(discriminator="type"),
]


def stream_json(msg: StreamMessage) -> str:
    """What goes over the WebSocket: camelCase, like every other JSON the API sends."""
    return msg.model_dump_json(by_alias=True)


def to_stream_message(event: BusEvent | DerivedEvent) -> StreamMessage:
    if isinstance(event, TagBatch):
        return TagsMessage(items=event.items)
    if isinstance(event, AlarmEvent):
        return AlarmMessage(item=event)
    if isinstance(event, IncidentEvent):
        return IncidentMessage(item=event.item)
    if isinstance(event, AnomalyEvent):
        return AnomalyMessage(item=event.item)
    if isinstance(event, ModeEvent):
        return ModeMessage(item=event)
    assert_never(event)


class StreamFilter(BaseModel):
    model_config = ConfigDict(frozen=True)

    assets: list[str]

    def matches(self, asset_path: str) -> bool:
        return any(
            asset_path == prefix or asset_path.startswith(prefix.rstrip("/") + "/")
            for prefix in self.assets
        )

    def apply(self, msg: StreamMessage) -> StreamMessage | None:
        if not isinstance(msg, TagsMessage):
            return msg
        items = [p for p in msg.items if self.matches(p.asset_path)]
        if not items:
            return None
        return msg if len(items) == len(msg.items) else TagsMessage(items=items)


class ClientQueue:
    """Bounded per-client queue: never blocks the producer, drops the oldest message when full."""

    def __init__(self, stream_filter: StreamFilter, maxsize: int = QUEUE_MAX) -> None:
        self.filter = stream_filter
        self._maxsize = maxsize
        self._items: deque[StreamMessage] = deque()
        self._dropped = 0
        self._ready = asyncio.Event()

    def qsize(self) -> int:
        return len(self._items)

    def put_nowait(self, msg: StreamMessage) -> None:
        filtered = self.filter.apply(msg)
        if filtered is None:
            return
        if len(self._items) >= self._maxsize:
            self._items.popleft()
            self._dropped += 1
        self._items.append(filtered)
        self._ready.set()

    async def get(self) -> StreamMessage:
        while True:
            if self._dropped:
                dropped, self._dropped = self._dropped, 0
                return LaggedMessage(dropped=dropped)
            if self._items:
                return self._items.popleft()
            self._ready.clear()
            await self._ready.wait()


class StreamHub:
    def __init__(self) -> None:
        self._clients: set[ClientQueue] = set()

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def register(self, stream_filter: StreamFilter) -> ClientQueue:
        q = ClientQueue(stream_filter)
        self._clients.add(q)
        return q

    def unregister(self, q: ClientQueue) -> None:
        self._clients.discard(q)

    def broadcast(self, msg: StreamMessage) -> None:
        for q in tuple(self._clients):
            q.put_nowait(msg)


__all__ = [
    "AlarmMessage",
    "AnomalyMessage",
    "ClientQueue",
    "HelloMessage",
    "IncidentMessage",
    "LaggedMessage",
    "ModeMessage",
    "StateMessage",
    "StreamFilter",
    "StreamHub",
    "StreamMessage",
    "TagsMessage",
    "stream_json",
    "to_stream_message",
]
