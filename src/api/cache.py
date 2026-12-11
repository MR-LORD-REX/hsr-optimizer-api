"""A bounded process-local cache. Request identity is attached after lookup."""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from time import monotonic


class ResultCache:
    def __init__(self, entries: int, seconds: int):
        self.entries, self.seconds = entries, seconds
        self.values: OrderedDict[str, tuple[float, dict]] = OrderedDict()

    def get(self, key: str) -> dict | None:
        row = self.values.get(key)
        if row is None:
            return None
        expires, value = row
        if expires <= monotonic():
            del self.values[key]
            return None
        self.values.move_to_end(key)
        return deepcopy(value)

    def put(self, key: str, value: dict):
        if not self.entries or not self.seconds:
            return
        cached = deepcopy(value)
        cached.pop("requestId", None)
        self.values[key] = (monotonic() + self.seconds, cached)
        self.values.move_to_end(key)
        while len(self.values) > self.entries:
            self.values.popitem(last=False)
