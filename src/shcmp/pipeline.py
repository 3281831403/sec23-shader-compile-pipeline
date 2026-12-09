"""End to end wiring.

``build`` turns a batch of descriptor lines into the state every later call works
against; ``plan`` answers one request; ``summarize`` and ``text`` expose the run
summary.

The intake takes the whole batch once, strictly refusing malformed descriptors
before they can touch any counter or compiled structure.  Every later job works
against the same compiled index and bounded cache.
"""

from __future__ import annotations

from . import Meter
from . import cache as cache_mod
from . import index as index_mod
from . import ingest as ingest_mod
from . import query as query_mod
from . import report as report_mod

DEFAULT_CAPACITY = 8


def build(lines, capacity=DEFAULT_CAPACITY, meter=None):
    """Build the state for a batch of descriptor lines."""
    meter = meter if meter is not None else Meter()
    records, reasons = ingest_mod.parse_lines(lines, meter=meter)
    for position, record in enumerate(records):
        record["id"] = position
    index_obj = index_mod.build(records)
    accepted = len(records)
    rejected = sum(reasons.values())
    return {
        "capacity": capacity,
        "records": records,
        "index": index_obj,
        "cache": cache_mod.Cache(capacity),
        "meter": Meter(),
        "stats": {
            "accepted": accepted,
            "rejected": rejected,
            "reject_reasons": reasons,
            "jobs": 0,
            "hits": 0,
            "indexed": index_obj["indexed"],
        },
    }


def plan(state, spec):
    """Answer one validated request; ``{"ok": bool, ...}``.

    A malformed request is refused before any work and leaves the cache, the
    counters and the index exactly as they were.
    """
    ok, reason = query_mod.validate(spec)
    if not ok:
        return {"ok": False, "reason": reason}
    hits = query_mod.run(state["index"], state["cache"], spec, meter=state["meter"])
    state["stats"]["jobs"] += 1
    state["stats"]["hits"] += len(hits)
    return {"ok": True, "hits": hits}


def summarize(state):
    """Return the run summary for a state."""
    return report_mod.build(state)


def text(state):
    """Return the rendered run summary for a state."""
    return report_mod.render(report_mod.build(state))
