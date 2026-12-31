"""The one error shape of the API (CONTRACT §5)."""

from uuid import uuid4

from pydantic import BaseModel

STATUS_CODES = {
    400: "bad_request",
    403: "local_only",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "too_large",
    422: "invalid",
    429: "rate_limited",
    500: "internal",
    503: "unavailable",
}


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        retryable: bool = False,
        fields: dict[str, str] | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.retryable = retryable
        self.fields = fields


class ErrorBody(BaseModel):
    code: str
    message: str
    retryable: bool
    request_id: str
    fields: dict[str, str] | None = None


def body(
    status: int,
    message: str,
    *,
    code: str | None = None,
    retryable: bool | None = None,
    fields: dict[str, str] | None = None,
    request_id: str | None = None,
) -> dict:
    return {
        "code": code or STATUS_CODES.get(status, "error"),
        "message": message,
        "retryable": status in (429, 503) if retryable is None else retryable,
        "request_id": request_id or uuid4().hex,
        "fields": fields,
    }


def not_found(what: str = "Item") -> ApiError:
    return ApiError(404, "not_found", f"{what} not found. Go back to the list and try again.")


def invalid(message: str, **fields: str) -> ApiError:
    return ApiError(422, "invalid", message, fields=fields or None)
