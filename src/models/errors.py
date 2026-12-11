"""Safe error responses shared by public HTTP routes."""
from __future__ import annotations

from .common import ApiModel


class ErrorDetail(ApiModel):
    code: str
    path: str | None = None
    message: str


class ErrorResponse(ApiModel):
    detail: ErrorDetail | list[ErrorDetail]
    requestId: str | None = None
