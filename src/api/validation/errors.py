"""Safe request-validation errors."""
from __future__ import annotations




class ContractError(ValueError):
    def __init__(self, code: str, path: str, message: str):
        super().__init__(message)
        self.code = code
        self.path = path
