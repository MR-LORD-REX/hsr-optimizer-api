"""Async client and public models for the HSR Optimizer API."""

from . import models
from .builds import CharacterInput, CharacterSnapshot, build_request
from .client import DEFAULT_BASE_URL, Client
from .errors import (
    APIError,
    HoyoVersionWarning,
    InvalidResponseError,
    ModelMismatchError,
    NotEligibleError,
    OptimizerError,
    TransportError,
)
from .models import (
    BenchmarkRequest,
    BenchmarkResponse,
    ConfiguredTeammate,
    CustomMain,
    FetchCharacterEnvelope,
)
from .version import __version__

__all__ = [
    "DEFAULT_BASE_URL",
    "APIError",
    "BenchmarkRequest",
    "BenchmarkResponse",
    "CharacterInput",
    "CharacterSnapshot",
    "Client",
    "ConfiguredTeammate",
    "CustomMain",
    "FetchCharacterEnvelope",
    "HoyoVersionWarning",
    "InvalidResponseError",
    "ModelMismatchError",
    "NotEligibleError",
    "OptimizerError",
    "TransportError",
    "__version__",
    "build_request",
    "models",
]
