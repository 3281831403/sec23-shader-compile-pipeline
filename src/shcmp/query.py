"""Request validation and result assembly.

A job names a target profile, a score floor and a cap on how many programs the
caller wants back.  Validation is strict and runs before any work: a malformed
request is refused with ``{"ok": False, "reason": ...}`` and leaves every counter,
the cache and the index untouched.

Assembly reads the tier postings already filed in result order (best score
first, name as the tie break).  On a cache miss the whole ranked tier is
admitted once; the score floor is applied first and the caller's limit trims the
remaining prefix, in the documented order.  A warm request reuses the resident
ranking, so its answer is identical to the cold one.

A cache miss charges one unit for entering the tier plus one unit per hit
emitted; a cache hit serves the stored answer and charges nothing, which keeps a
warm replay free.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = frozenset(("tier", "min_score", "limit"))
_INTEGERS = (int,)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != _FIELDS:
        return False, "bad_keys"
    if not isinstance(spec["tier"], str) or spec["tier"] not in index_mod.TIER_BY_NAME:
        return False, "bad_tier"
    floor = spec["min_score"]
    if not isinstance(floor, _INTEGERS) or isinstance(floor, bool) or not (0 <= floor <= SCORE_MAX):
        return False, "bad_min_score"
    limit = spec["limit"]
    if not isinstance(limit, _INTEGERS) or isinstance(limit, bool) or not (1 <= limit <= LIMIT_MAX):
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["name"],
        "profile": name,
        "score": score,
        "instr": record["instr"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a validated request."""
    meter = meter if meter is not None else Meter()
    name = spec["tier"]
    limit = spec["limit"]
    floor = spec["min_score"]
    by_id = index["_by_id"]

    ranked = cache.get(spec)
    if ranked is None:
        # The ranked tier is built once at index time; admission only stores it.
        ranked = tuple(index["_order"][name])
        cache.put(spec, ranked)
        admitted = True
    else:
        admitted = False

    chosen = []
    for score, record_id in ranked:
        if score < floor:
            break
        chosen.append((score, record_id))
        if len(chosen) == limit:
            break
    if admitted:
        meter.charge(1 + len(chosen))
    return [_hit(by_id[record_id], name, score) for score, record_id in chosen]
