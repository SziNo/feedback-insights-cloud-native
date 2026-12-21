"""One error format for every error response.

    {"error": {"code": "not_found", "message": "...", "requestId": "..."}}

The frontend can show `message` and handle `code` the same way for every endpoint,
and the `requestId` lets a user's screenshot be matched with the log line.
"""

import json
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


def error_payload(code: str, message: str, request_id: str | None, **extra: Any) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message, "requestId": request_id}
    error.update(extra)
    return {"error": error}


def error_body(code: str, message: str, request_id: str | None) -> bytes:
    """The same payload as raw bytes, for the middleware's last-resort 500."""
    return json.dumps(error_payload(code, message, request_id)).encode()


class ApiError(StarletteHTTPException):
    """An HTTP error with its own machine-readable code, e.g. `csrf_failed`.

    The status alone is not enough for the frontend: a 403 may mean "not your
    role", "CSRF token missing" or "change your password first", and each needs a
    different reaction.
    """

    def __init__(
        self, status_code: int, code: str, message: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(status_code=status_code, detail=message, headers=headers)
        self.code = code


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _code_for(status: int) -> str:
    try:
        # 404 -> "not_found", 405 -> "method_not_allowed"
        return HTTPStatus(status).phrase.lower().replace(" ", "_").replace("-", "_")
    except ValueError:
        return "error"


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(
                exc.code if isinstance(exc, ApiError) else _code_for(exc.status_code),
                message,
                _request_id(request),
            ),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Only where and what, never the rejected input itself: it may be a
        # password or a customer's text.
        details = [
            {
                "loc": list(err.get("loc", ())),
                "msg": err.get("msg", ""),
                "type": err.get("type", ""),
            }
            for err in exc.errors()
        ]
        payload = error_payload(
            "validation_error", "The request is not valid.", _request_id(request), details=details
        )
        return JSONResponse(status_code=422, content=payload)
