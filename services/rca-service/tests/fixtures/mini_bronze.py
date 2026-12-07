import csv
import json
from pathlib import Path

HEADER = [
    "gateway_ts", "gateway_ts_berlin", "msg_source", "msg_destination", "mcap", "payload_type",
    "http_code", "event_id", "value", "topic", "partition", "offset", "timestamp",
    "timestampType", "id", "eventhub_ts", "landing_ts", "eh_enqueued_date", "valid", "source",
    "year", "month", "day", "_rescued_data", "bronze_ts",
]  # fmt: skip

BASE_MS = 1_795_090_975_100  # 2026-11-19T12:22:55.100Z
STEP_MS = 1_000

STACKING_ROWS = 17
TOTAL_ROWS = 20
KEPT_ROWS = 18

# Fixed permutation of 0..19: row i of the file carries time slot _ORDER[i].
_ORDER = [13, 4, 19, 0, 8, 16, 2, 11, 6, 18, 1, 9, 15, 5, 12, 3, 17, 7, 10, 14]


def _value(source: str, destination: str, ts: int, payload_type: int) -> str:
    return json.dumps(
        {
            "meta": {
                "source_id": source,
                "primary_destination_id": destination,
                "interface_class_id": 0,
                "payload_type_id": payload_type,
                "gateway_ts": ts,
                "event_id": str(ts - 50),
                "http_code": 0,
            },
            "data": {
                "alert_number": 38180,
                "alert_type": "info",
                "alert_text": " ",
                "alert_state": "reset",
            },
        },
        separators=(",", ":"),
    )


def _slot_spec(slot: int) -> tuple[str, str]:
    """(msg_source, msg_destination) for a time slot: 17 stacking, 1 MES answer, 2 other."""
    if slot == 17:
        return "mes", "de.sz.cp:1.stacking:7.machine"
    if slot in (5, 12):
        return "de.sz.fa:1.final-seal:1.machine", "mes"
    return f"de.sz.cp:1.stacking:{7 + slot % 2}.machine", "mes"


def write_mini_bronze(path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(HEADER)
        for slot in _ORDER:
            ts = BASE_MS + slot * STEP_MS
            source, destination = _slot_spec(slot)
            row = dict.fromkeys(HEADER, "")
            row.update(
                gateway_ts=str(ts),
                gateway_ts_berlin="1970-01-01T00:00:00.000Z",  # never read
                msg_source=source,
                msg_destination=destination,
                mcap="MCAP01-02",
                payload_type="33",
                http_code="0",
                event_id=str(ts - 50),
                value=_value(source, destination, ts, 33),
                topic="evh-events",
                valid="true",
                year="2026",
                month="11",
                day="19",
                _rescued_data="null",
            )
            writer.writerow([row[c] for c in HEADER])
