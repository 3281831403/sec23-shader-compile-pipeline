"""Run summary.

The summary is the flat counter record the build engineers read after a shader
bake: intake counters, index and cache counters, plus the busiest 着色阶段
values as ``[stage, count]`` pairs ordered by count then name.  It carries no
wall clock or other per call state, so the same state always renders to the same
text and ``json.loads(text)`` equals the summary exactly.
"""

from __future__ import annotations

import json

VERSION = "1"


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache = state["cache"]

    per_kind = {}
    for record in state["records"]:
        name = record["stage"]
        per_kind[name] = per_kind.get(name, 0) + 1
    busiest = sorted(per_kind.items(), key=lambda entry: (-entry[1], entry[0]))[:3]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    cache_stats = cache.stats()
    return {
        "clips": accepted,
        "rejected": rejected,
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "total": accepted + rejected,
        "indexed": int(stats.get("indexed", 0)),
        "jobs": int(stats.get("jobs", 0)),
        "hits": int(stats.get("hits", 0)),
        "cache_hits": int(cache_stats["hits"]),
        "cache_misses": int(cache_stats["misses"]),
        "top_stages": [[name, count] for name, count in busiest],
        "version": VERSION,
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, sort_keys=True)
