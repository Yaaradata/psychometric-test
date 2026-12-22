"""Error bodies and the non-echoing handlers (C9). Shape = `Error` in api/openapi.yaml."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.safety.logging import scrub

_MESSAGES = {
    "VALIDATION_ERROR": "The request was not valid.",
    "TEXT_TOO_LONG": "That text is too long.",
    "PAYLOAD_TOO_LARGE": "The request is too large.",
    "ORIGIN_REJECTED": "Request origin not allowed.",
    "NOT_FOUND": "Not found.",
    "UNAUTHENTICATED": "Sign in required.",
    "FORBIDDEN": "Not allowed.",
    "INTERNAL": "Something went wrong.",
    "INVALID_CODE": "That code did not match. Check it and try again.",
    "SESSION_EXPIRED": "This test has expired. Start fresh.",
    "RESUME_LOCKED": "Too many tries. Please wait a little and try again.",
    "SESSION_PAUSED": "This test is paused.",
    "STATE_CONFLICT": "That step is not available now.",
    "SEQ_GAP": "An earlier step is missing.",
    "RATE_LIMITED": "Too many requests. Please wait a little and try again.",
    "SELF_APPROVAL": "A different fact checker must approve this change.",
    "WARNINGS_NOT_CLEARED": "Clear every blocking warning before approving.",
}
_STATUS_CODES = {401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND"}


def error_body(
    code: str, request_id: str | None, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": _MESSAGES.get(code, code)}
    if details:
        err["details"] = details
    if request_id:
        err["request_id"] = request_id
    return {"error": err}


def error_response(
    status: int,
    code: str,
    request_id: str | None,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(error_body(code, request_id, details), status_code=status, headers=headers)


def _request_id(request: Request) -> str | None:
    rid = request.scope.get("state", {}).get("request_id")
    return rid if isinstance(rid, str) else None


class ApiError(Exception):
    """Raised by routers and services; rendered as the `Error` body with no echo of input."""

    def __init__(
        self,
        status: int,
        code: str,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.details = details
        self.headers = headers


async def api_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    return error_response(exc.status, exc.code, _request_id(request), exc.details, exc.headers)


async def validation_handler(request: Request, exc: Exception) -> JSONResponse:
    """422 with field paths and error types only. Never `input`, `msg` or `ctx` (C9)."""
    assert isinstance(exc, RequestValidationError)
    max_chars = request.app.state.settings.max_text_chars
    fields: list[dict[str, str]] = []
    too_long = False
    for err in exc.errors():
        parts = [p for p in err.get("loc", ()) if p != "body"]
        if err.get("type") == "extra_forbidden" and parts:
            parts[-1] = "*"  # the key was chosen by the client
        path = ".".join(scrub(str(p))[:64] for p in parts)
        fields.append({"path": path, "type": str(err.get("type", "invalid"))})
        ctx = err.get("ctx") or {}
        if err.get("type") == "string_too_long" and ctx.get("max_length") == max_chars:
            too_long = True
    code = "TEXT_TOO_LONG" if too_long else "VALIDATION_ERROR"
    return error_response(422, code, _request_id(request), {"fields": fields})


async def http_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = _STATUS_CODES.get(
        exc.status_code, "VALIDATION_ERROR" if exc.status_code == 405 else "INTERNAL"
    )
    return error_response(exc.status_code, code, _request_id(request))


def install(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_handler)
    app.add_exception_handler(StarletteHTTPException, http_handler)
