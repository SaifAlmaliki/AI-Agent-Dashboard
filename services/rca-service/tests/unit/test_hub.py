from datetime import UTC, datetime

from rca.core.models import AlarmEvent, ModeEvent, StackerState, TagBatch, TagPoint
from rca.ingest.hub import (
    AlarmMessage,
    ClientQueue,
    HelloMessage,
    LaggedMessage,
    ModeMessage,
    StateMessage,
    StreamFilter,
    StreamHub,
    TagsMessage,
    to_stream_message,
)

TS = datetime(2026, 1, 1, tzinfo=UTC)


def point(asset_path: str, tag: str = "x", value: float = 1.0) -> TagPoint:
    return TagPoint(
        asset_path=asset_path,
        tag=tag,
        value=value,
        unit=None,
        quality="good",
        timestamp=TS,
        gateway_ts=TS,
        source="mqtt",
        raw_key=tag,
    )


def state(stacker: int = 7) -> StackerState:
    return StackerState(
        stacker=stacker,
        status="running",
        since=TS,
        packml_state=6,
        packml_mode=1,
        active_alarms=0,
        top_alarm=None,
        last_seen=TS,
    )


def alarm() -> AlarmEvent:
    return AlarmEvent(
        asset_path="de.sz/cp/stacking/7/E",
        stacker=7,
        station="E",
        alert_number=1,
        alert_type="alarm",
        text="t",
        state="active",
        timestamp=TS,
        event_id="e1",
        source="mqtt",
    )


def mode() -> ModeEvent:
    return ModeEvent(
        asset_path="de.sz/cp/stacking/7",
        stacker=7,
        mode="automatic",
        state="activated",
        timestamp=TS,
        source="mqtt",
    )


async def test_hub_filters_tags_by_asset():
    hub = StreamHub()
    q7 = hub.register(StreamFilter(assets=["de.sz/cp/stacking/7"]))
    q_none = hub.register(StreamFilter(assets=[]))
    q_other = hub.register(StreamFilter(assets=["de.sz/cp/stacking/8"]))
    assert hub.client_count == 3

    hub.broadcast(
        TagsMessage(
            items=[
                point("de.sz/cp/stacking/7/E", "a"),
                point("de.sz/cp/stacking/70/E", "b"),
                point("de.sz/cp/stacking/7", "c"),
                point("de.sz/cp/stacking/8/E", "d"),
            ]
        )
    )
    hub.broadcast(StateMessage(item=state()))

    msg = await q7.get()
    assert isinstance(msg, TagsMessage)
    assert [p.tag for p in msg.items] == ["a", "c"]
    assert isinstance(await q7.get(), StateMessage)

    msg = await q_other.get()
    assert isinstance(msg, TagsMessage)
    assert [p.tag for p in msg.items] == ["d"]

    # the empty filter receives no tag message, only the state that follows
    assert isinstance(await q_none.get(), StateMessage)
    assert q_none.qsize() == 0


async def test_hub_filter_with_no_match_delivers_nothing():
    hub = StreamHub()
    q = hub.register(StreamFilter(assets=["de.sz/cp/stacking/7"]))
    hub.broadcast(TagsMessage(items=[point("de.sz/cp/stacking/70/E")]))
    assert q.qsize() == 0


async def test_hub_always_sends_state():
    hub = StreamHub()
    q = hub.register(StreamFilter(assets=[]))
    hub.broadcast(StateMessage(item=state()))
    hub.broadcast(AlarmMessage(item=alarm()))
    hub.broadcast(ModeMessage(item=mode()))
    hub.broadcast(HelloMessage(source_mode="replay", states=[state()]))
    hub.broadcast(LaggedMessage(dropped=3))
    got = [await q.get() for _ in range(5)]
    assert [m.type for m in got] == ["state", "alarm", "mode", "hello", "lagged"]


async def test_hub_unregister_stops_delivery():
    hub = StreamHub()
    q = hub.register(StreamFilter(assets=[]))
    hub.unregister(q)
    hub.unregister(q)
    assert hub.client_count == 0
    hub.broadcast(StateMessage(item=state()))
    assert q.qsize() == 0


async def test_hub_drops_oldest_for_slow_client():
    hub = StreamHub()
    q = hub.register(StreamFilter(assets=["de.sz/cp/stacking/7"]))
    for i in range(1, 1006):
        hub.broadcast(TagsMessage(items=[point("de.sz/cp/stacking/7/E", "t", float(i))]))

    first = await q.get()
    assert first == LaggedMessage(dropped=5)
    assert first.model_dump() == {"type": "lagged", "dropped": 5}
    for expected in range(6, 1006):
        msg = await q.get()
        assert isinstance(msg, TagsMessage)
        assert msg.items[0].value == float(expected)
    assert q.qsize() == 0


async def test_lagged_count_resets_after_delivery():
    q = ClientQueue(StreamFilter(assets=[]), maxsize=2)
    for i in range(4):
        q.put_nowait(LaggedMessage(dropped=i))
    assert await q.get() == LaggedMessage(dropped=2)
    assert await q.get() == LaggedMessage(dropped=2)
    assert await q.get() == LaggedMessage(dropped=3)
    q.put_nowait(StateMessage(item=state()))
    assert isinstance(await q.get(), StateMessage)


def test_to_stream_message_maps_every_event_kind():
    batch = TagBatch(items=[point("de.sz/cp/stacking/7/E")])
    assert to_stream_message(batch) == TagsMessage(items=batch.items)
    assert to_stream_message(alarm()) == AlarmMessage(item=alarm())
    assert to_stream_message(mode()) == ModeMessage(item=mode())
