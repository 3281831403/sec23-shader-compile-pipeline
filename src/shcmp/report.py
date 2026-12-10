"""Run summary.

The summary is the only thing most operators look at, so it stays small and
flat: counters plus the busiest 着色阶段 values, as ``(stage, count)`` pairs.
Everything in it is a pure function of the built state, so replaying the same
batch renders byte identical text and a slow run is diagnosed from the meters
rather than from a wall clock reading.
"""

from __future__ import annotations

import json


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]

    per_kind = {}
    for record in state["records"]:
        name = record["stage"]
        per_kind[name] = per_kind.get(name, 0) + 1
    busiest = sorted(per_kind.items(), key=lambda pair: (-pair[1], pair[0]))[:3]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    cache_stats = state["cache"].stats()
    return {
        "clips": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "indexed": int(state["index"].get("indexed", 0)),
        "jobs": int(stats.get("jobs", 0)),
        "hits": int(stats.get("hits", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_stages": [[name, count] for name, count in busiest],
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1, sort_keys=True)
