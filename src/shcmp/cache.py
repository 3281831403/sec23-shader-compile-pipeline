"""Bounded store for assembled shader program results.

The key of an entry is the 目标档 and the limit: the two things that decide
how long a result list may be.  When the store is full one resident is dropped
so a burst of distinct requests cannot grow it without bound; the victim is
always the least recently used entry, which keeps admission deterministic and
never biases against a hot request.

A capacity of zero is legal and simply means nothing is retained: every request
is answered from the index.  Answers therefore never depend on the capacity.

Values are handed back exactly as they were stored.
"""

from __future__ import annotations


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = {}
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("tier"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            value = self._data.pop(key)
            self._data[key] = value  # refresh recency
            return value
        self.misses += 1
        return None

    def put(self, spec, value):
        key = self.key_of(spec)
        if self.capacity == 0:
            return
        if key in self._data:
            del self._data[key]
        elif len(self._data) >= self.capacity:
            victim = next(iter(self._data))
            del self._data[victim]
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return sorted(self._data, key=repr)
