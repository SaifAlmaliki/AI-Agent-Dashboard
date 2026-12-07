import json
import logging

import pytest
import structlog

from rca.core.logging import RedactTokenFilter, configure_logging


def test_logging_emits_json_to_stdout(capsys):
    configure_logging("INFO")
    log = structlog.get_logger()
    log.debug("hidden")
    log.info("hello", reason="x")
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert event["event"] == "hello" and event["reason"] == "x" and event["level"] == "info"


def _uvicorn_record(logger: str, msg: str, *args) -> logging.LogRecord:
    return logging.LogRecord(logger, logging.INFO, __file__, 1, msg, args, None)


def test_access_log_redacts_the_token_but_keeps_other_params():
    record = _uvicorn_record(
        "uvicorn.access",
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:5000",
        "GET",
        "/v1/stream?token=abc.def.ghi&assets=x",
        "1.1",
        200,
    )
    assert RedactTokenFilter().filter(record) is True
    line = record.getMessage()
    assert "abc.def.ghi" not in line
    assert "/v1/stream?token=REDACTED&assets=x" in line
    assert record.args[-1] == 200 and record.args[0] == "127.0.0.1:5000"


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/v1/stream?assets=x&token=abc.def.ghi", "/v1/stream?assets=x&token=REDACTED"),
        ("/v1/stream?token=abc.def.ghi", "/v1/stream?token=REDACTED"),
        ("/v1/stream?mytoken=keep&assets=x", "/v1/stream?mytoken=keep&assets=x"),
        ("/v1/assets", "/v1/assets"),
    ],
)
def test_redaction_only_touches_the_token_parameter(path, expected):
    record = _uvicorn_record("uvicorn.error", '%s - "WebSocket %s" [accepted]', "c", path)
    RedactTokenFilter().filter(record)
    assert record.args == ("c", f"{expected}")


def test_configure_logging_attaches_the_filter_once_to_the_uvicorn_loggers():
    configure_logging("INFO")
    configure_logging("INFO")
    for name in ("uvicorn.access", "uvicorn.error"):
        filters = [f for f in logging.getLogger(name).filters if isinstance(f, RedactTokenFilter)]
        assert len(filters) == 1


def test_a_logged_uvicorn_access_line_has_no_token(capsys):
    configure_logging("INFO")
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "c", "GET", "/v1/stream?token=abc.def.ghi&assets=x", "1.1", 403
    )
    out = capsys.readouterr().out
    assert "abc.def.ghi" not in out and "token=REDACTED&assets=x" in out
