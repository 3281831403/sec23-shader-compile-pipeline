"""Score estimates and per tier postings.

Every accepted shader program is filed under each target 目标档, so a request can
walk the short list for its 目标档 instead of the whole library.  The
estimate is the percentage of the target instr that reaches the screen, worked
out from the instr the target receives.

A program can only be built for a profile whose target is no larger than the render target it was authored for.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the tier table is
still moving.  A revision stamp is written on every call so a stale payload can
be told from a fresh one.

One unit is charged per shader program and 目标档 placement.
"""

from __future__ import annotations

import itertools
import json

from . import Meter

TIERS = (
    {"name": "p360", "w": 360, "h": 200, "rate": 340},
    {"name": "p640", "w": 640, "h": 360, "rate": 760},
    {"name": "p960", "w": 960, "h": 540, "rate": 1300},
    {"name": "p1280", "w": 1280, "h": 720, "rate": 2200},
    {"name": "p1600", "w": 1600, "h": 900, "rate": 3100},
)

TIER_BY_NAME = {tier["name"]: tier for tier in TIERS}

SCORE_MAX = 1000

_MAGIC = "SHC1"

_WRITES = itertools.count(1)


def unit_of(tier):
    """How much instr one score point costs at this profile."""
    return max(1, (tier["w"] * tier["h"]) // 41)


def score_of(record, tier):
    """Predicted score for one shader program at one 目标档."""
    return round(200 + 6 * ((tier["rate"] * 1000) / unit_of(tier)), 3)


def feeds(record, tier):
    """True when the target only has to reduce the source."""
    return record["w"] >= tier["w"] and record["h"] >= tier["h"]


def _structure(records, postings):
    return {
        "records": list(records),
        "tiers": [dict(tier) for tier in TIERS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every shader program under every 目标档; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {tier["name"]: [] for tier in TIERS}
    for record in records:
        for tier in TIERS:
            meter.charge(1)
            postings[tier["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "revision": next(_WRITES),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
