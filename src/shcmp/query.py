"""Request validation and result assembly.

A job names a target profile, a score floor and a cap on how many programs the
caller wants back.  A request is accepted only when it carries exactly those
three keys, the profile is one of the five names in the tier table, the floor is
an integer inside ``0..SCORE_MAX`` and the limit is an integer inside
``1..LIMIT_MAX``.  Anything else is refused with a short reason and leaves the
run counters and the resident store untouched.

Assembly walks the ordered table for the requested 目标档 -- already narrowed to
the programs that can serve it and ordered best first -- and applies the score
floor while collecting at most the requested number of rows.  The ordered table
is a fixed function of the accepted records, so the same request answers the
same whether it was served from the store or built from scratch.

One unit is charged per emitted hit, and nothing for a request the store already
knows.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = index_mod.SCORE_MAX
LIMIT_MAX = 50

_FIELDS = ("tier", "min_score", "limit")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    name = spec["tier"]
    if not isinstance(name, str) or name not in index_mod.TIER_BY_NAME:
        return False, "bad_tier"
    if not _is_int(spec["min_score"]):
        return False, "bad_min_score"
    if not 0 <= spec["min_score"] <= SCORE_MAX:
        return False, "bad_min_score"
    if not _is_int(spec["limit"]):
        return False, "bad_limit"
    if not 1 <= spec["limit"] <= LIMIT_MAX:
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["name"],
        "profile": name,
        "score": int(score),
        "instr": int(record["instr"]),
    }


def _ordered_rows(index, name):
    return index["ordered"].get(name, ())


def run(index, cache, spec, meter=None):
    """Assemble the hits for a request; an invalid request yields ``[]``."""
    ok, _reason = validate(spec)
    if not ok:
        return []

    meter = meter if meter is not None else Meter()
    name = spec["tier"]
    limit = spec["limit"]
    floor = spec["min_score"]

    rows = cache.get(spec)
    fresh = rows is None
    if fresh:
        # The key is the 目标档 and the limit, so the stored value must not
        # depend on the score floor: keep the best ``limit`` rows and apply the
        # floor on the way out.  Truncating before the floor is exact because
        # every row past the head scores no higher than every row kept.
        rows = list(_ordered_rows(index, name))[:limit]
        cache.put(spec, [dict(hit) for hit in rows])

    hits = [dict(hit) for hit in rows if hit["score"] >= floor][:limit]
    if fresh:
        meter.charge(len(hits))
    return hits
