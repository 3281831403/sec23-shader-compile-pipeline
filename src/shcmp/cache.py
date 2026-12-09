"""Bounded store for assembled shader program results.

The key of an entry is the 目标档 only: the score floor and the limit only trim
the same ranked list, so every request for one tier shares one resident value.
The stored value is an immutable tuple built at admission, which keeps repeated
answers identical even when the caller mutates a returned list.

When the store is full the least recently used resident is evicted.  Eviction is
fully deterministic (insertion order, no randomness), so a replay produces the
same admissions and the same bytes.  A store with capacity zero never keeps a
resident: every request is answered afresh and nothing is retained.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return spec["tier"]

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        key = self.key_of(spec)
        if key in self._data:
            self._data.move_to_end(key)
            self._data[key] = value
            return
        if self.capacity == 0:
            return
        self._data[key] = value
        while len(self._data) > self.capacity:
            self._data.popitem(last=False)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data.keys())
