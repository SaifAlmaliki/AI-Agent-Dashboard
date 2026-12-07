import logging
import re
import sys

import structlog

_TOKEN_PARAM = re.compile(r"(?<=[?&])token=[^&\s\"]*")
UVICORN_LOGGERS = ("uvicorn.access", "uvicorn.error")


class RedactTokenFilter(logging.Filter):
    """Replaces the `token` query parameter in the string args uvicorn logs for each request.

    uvicorn logs the request path with its query string as a %-format argument (access lines
    and the WebSocket "[accepted]" line), so only the args are rewritten, never the format.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                _TOKEN_PARAM.sub("token=REDACTED", arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        return True


def _redact_uvicorn_tokens() -> None:
    for name in UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactTokenFilter) for f in logger.filters):
            logger.addFilter(RedactTokenFilter())


def configure_logging(level: str) -> None:
    _redact_uvicorn_tokens()
    numeric = logging.getLevelNamesMapping().get(level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=numeric, force=True)
    # asyncua logs every subscription publish (a full DataValue dump per second) at INFO
    logging.getLogger("asyncua").setLevel(max(numeric, logging.WARNING))
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )
