"""Structured, payload-free HTTP and compatibility diagnostics."""

from __future__ import annotations

import httpx
from pydantic import ValidationError

from .models import CapabilitiesResponse, ErrorDetail, ErrorResponse
from .version import __version__


class HoyoVersionWarning(UserWarning):
    """Installed and server-side hoyo-py versions differ. The build will be tried."""


class OptimizerError(Exception):
    """Base exception for SDK failures."""


class TransportError(OptimizerError):
    """No HTTP response was received, for example after a timeout."""


class InvalidResponseError(OptimizerError):
    """A successful response did not match the expected output model."""


class APIError(OptimizerError):
    """An API failure with safe validation details, when available."""

    sdk_version = __version__
    _prefix = ""

    def _status_text(self) -> str:
        return f"HTTP {self.status_code}"

    def __init__(
        self,
        status_code: int,
        details: list[ErrorDetail],
        *,
        request_id: str | None = None,
        retry_after: str | None = None,
        capabilities: CapabilitiesResponse | None = None,
        hoyo_py_version: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.details = details
        self.code = details[0].code
        self.path = details[0].path
        self.request_id = request_id
        self.retry_after = retry_after
        self.api_version = capabilities.apiVersion if capabilities else None
        self.supported_hoyo_py_version = (
            capabilities.supportedHoyoPyVersion if capabilities else None
        )
        self.hoyo_py_version = hoyo_py_version

        location = f" at {self.path}" if self.path else ""
        message = f"{self._prefix}{self._status_text()} [{self.code}]{location}. {details[0].message}"
        if capabilities and status_code in (400, 422):
            message += f" Installed hoyo-py {self.hoyo_py_version}."
            if self.supported_hoyo_py_version == "unknown":
                message += " The server did not advertise its supported hoyo-py version."
            else:
                message += (
                    f" API {self.api_version} supports hoyo-py {self.supported_hoyo_py_version}."
                )
            message += f" hsr-opt {self.sdk_version}."
        super().__init__(message)


class NotEligibleError(APIError, ValueError):
    """The SDK rejected an ineligible build before making any HTTP request."""

    def __init__(self, detail: ErrorDetail) -> None:
        # Retain the API's validation status for existing APIError handlers.
        super().__init__(422, [detail])

    def _status_text(self) -> str:
        return "Benchmark build is not eligible"


class ModelMismatchError(APIError):
    """The API rejected the character model or its source schema."""

    _prefix = "Character model mismatch. "


def api_error(
    response: httpx.Response,
    capabilities: CapabilitiesResponse | None = None,
    hoyo_py_version: str | None = None,
) -> APIError:
    request_id = response.headers.get("X-Request-ID")
    try:
        error = ErrorResponse.model_validate_json(response.content)
    except ValidationError:
        # Reverse proxies can return HTML or arbitrary JSON. Never echo it.
        details = [ErrorDetail(code="HTTP_ERROR", message="The optimizer request failed.")]
    else:
        details = error.detail if isinstance(error.detail, list) else [error.detail]
        request_id = request_id or error.requestId
        if not details:
            details = [ErrorDetail(code="HTTP_ERROR", message="The optimizer request failed.")]

    # FastAPI reports structural errors with a body.* location. Game rules
    # (e.g. incomplete relics) have their own codes and are ordinary API errors.
    model_error = any(
        item.code in {"UNSUPPORTED_FETCH_SCHEMA", "MODEL_MISMATCH"}
        or item.path in ("body", "body.mainCharacter")
        or (item.path or "").startswith("body.mainCharacter.")
        for item in details
    )
    error_type = APIError
    if capabilities and response.status_code in (400, 422) and model_error:
        error_type = ModelMismatchError
    return error_type(
        response.status_code,
        details,
        request_id=request_id,
        retry_after=response.headers.get("Retry-After"),
        capabilities=capabilities,
        hoyo_py_version=hoyo_py_version,
    )
