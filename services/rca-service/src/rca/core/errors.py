"""One error body for every non-2xx: `{"detail": "<human message>", "code": "<machine_code>"}`."""

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = structlog.get_logger()

STATUS_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "too_large",
    422: "invalid_request",
    503: "unavailable",
}
INVALID_REQUEST = "The request isn't valid."
NO_ACCESS = "You don't have access to this."


class DomainError(Exception):
    """A rule of the app was broken. `detail` is the message the user sees."""

    status = 400
    code = "bad_request"

    def __init__(self, detail: str, *, code: str | None = None, status: int | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status


class NotFound(DomainError):
    status, code = 404, "not_found"


class Unauthorized(DomainError):
    status, code = 401, "unauthorized"


class Forbidden(DomainError):
    status, code = 403, "forbidden"


class Conflict(DomainError):
    status, code = 409, "conflict"


class Validation(DomainError):
    status, code = 400, "invalid"


class Unprocessable(DomainError):
    status, code = 422, "invalid_request"


class LimitReached(DomainError):
    status, code = 409, "limit_reached"


class Gone(DomainError):
    status, code = 410, "gone"


class Locked(DomainError):
    status, code = 423, "locked"


class PasswordChangeRequired(DomainError):
    status, code = 403, "password_change_required"


class Unavailable(DomainError):
    status, code = 503, "unavailable"


def _body(detail: str, code: str, status: int, headers: dict[str, str] | None = None):
    return JSONResponse({"detail": detail, "code": code}, status_code=status, headers=headers)


async def _domain_error(_request: Request, exc: DomainError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
    return _body(exc.detail, exc.code, exc.status, headers)


async def _http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code = STATUS_CODES.get(exc.status_code, f"http_{exc.status_code}")
    detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
    return _body(detail, code, exc.status_code, dict(exc.headers) if exc.headers else None)


async def _validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    return _body(INVALID_REQUEST, STATUS_CODES[422], 422)


async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
    # Starlette's server middleware answers with this body, then re-raises so the server also
    # logs the traceback; the client never sees it
    log.error("unhandled_error", error=repr(exc), path=request.url.path)
    return _body("Something went wrong.", "internal", 500)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(Exception, _unhandled)
    app.add_exception_handler(DomainError, _domain_error)
    app.add_exception_handler(StarletteHTTPException, _http_exception)
    app.add_exception_handler(RequestValidationError, _validation_error)
