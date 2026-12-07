import json

import structlog

from rca.core.logging import configure_logging


def test_logging_emits_json_to_stdout(capsys):
    configure_logging("INFO")
    log = structlog.get_logger()
    log.debug("hidden")
    log.info("hello", reason="x")
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert event["event"] == "hello" and event["reason"] == "x" and event["level"] == "info"
