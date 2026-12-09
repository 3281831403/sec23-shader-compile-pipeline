"""Public checks for the shader program 着色器编译 pipeline.

The batch below is generated deterministically so a failure is reproducible.
Nothing here measures a budget; it pins the contract the counted targets are
built on: what a batch reports about itself, what a hit looks like, how the
score floor narrows a result, that the payload round-trips and that the summary
carries the documented fields.
"""

from __future__ import annotations

import json
import random
import re

from shcmp import cache, index, pipeline, query

GEOMETRIES = (
    (3840, 2160),
    (1920, 1080),
    (1600, 900),
    (1280, 720),
    (1152, 648),
    (960, 540),
    (768, 432),
    (640, 360),
)
RATES = (340, 560, 820, 1300, 2000, 3100, 4800, 7600, 13000)
KINDS = ("vert", "frag", "comp", "geom")
SPANS = (5000, 9000, 18000, 36000, 72000, 144000)
TIERS = index.TIERS
TIER_BY_NAME = index.TIER_BY_NAME
SCORE_MAX = 1000
PREFIX = "s"

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")


def make_lines(seed, n):
    """Deterministic batch of well formed descriptor lines."""
    rng = random.Random(seed)
    lines = []
    for position in range(n):
        width, height = rng.choice(GEOMETRIES)
        kind = rng.choice(KINDS)
        if rng.random() < 0.15:
            kind = kind.upper()
        lines.append(
            "%s%04d|%s|%d|%d|%d|%d"
            % (PREFIX, position + 1, kind, width, height, rng.choice(RATES), rng.choice(SPANS))
        )
    return lines


def bad_lines():
    """Eight malformed descriptor lines covering the rejection reasons."""
    return [
        "not-a-shader program-line",
        "s0001|vert|1920|1080|8000",
        "S0001|vert|1920|1080|8000|120000",
        "s0001|zz9|1920|1080|8000|120000",
        "s0001|vert|1921|1080|8000|120000",
        "s0001|vert|1920|99999|8000|120000",
        "s0001|vert|1920|1080|100|120000",
        "s0001|vert|1920|1080|8000|500",
    ]


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    items = []
    for line in lines:
        parts = line.strip().split("|")
        if len(parts) != 6:
            continue
        name, kind, w_text, h_text, rate_text, span_text = parts
        if not _NAME.match(name):
            continue
        kind = kind.lower()
        if kind not in KINDS:
            continue
        if not _DIGITS.match(w_text) or not _DIGITS.match(h_text):
            continue
        if not _DIGITS.match(rate_text) or not _DIGITS.match(span_text):
            continue
        width, height = int(w_text), int(h_text)
        rate, span = int(rate_text), int(span_text)
        if width % 2 or height % 2:
            continue
        if not (128 <= width <= 7680 and 128 <= height <= 4320):
            continue
        if not (200 <= rate <= 80000):
            continue
        if not (1000 <= span <= 3600000):
            continue
        items.append(
            {
                "id": len(items),
                "name": name,
                "stage": kind,
                "w": width,
                "h": height,
                "instr": rate,
                "us": span,
            }
        )
    return items


def reference_score(item, tier):
    unit = max(1, (tier["w"] * tier["h"]) // 41)
    rate = item["instr"] if item["instr"] < tier["rate"] else tier["rate"]
    return min(1000, max(0, 200 + 6 * ((rate * 1000) // unit)))


def reference_hits(items, spec):
    tier = TIER_BY_NAME[spec["tier"]]
    rows = []
    for item in items:
        if item["w"] < tier["w"] or item["h"] < tier["h"]:
            continue
        score = reference_score(item, tier)
        if score < spec["min_score"]:
            continue
        rows.append((score, item))
    rows.sort(key=lambda pair: (-pair[0], pair[1]["name"]))
    return [
        {"id": item["name"], "profile": tier["name"], "score": score, "instr": item["instr"]}
        for score, item in rows[: spec["limit"]]
    ]


def test_batch_counts_clean_and_malformed():
    lines = make_lines(21, 40) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["clips"] == 40
    assert report["rejected"] == len(bad_lines())
    assert report["total"] == len(lines)
    assert sum(report["reject_reasons"].values()) == len(bad_lines())


def test_request_shape_and_order():
    lines = make_lines(22, 60)
    state = pipeline.build(lines)
    spec = {"tier": "p1280", "min_score": 250, "limit": 5}
    answer = pipeline.plan(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    assert isinstance(hits, list) and len(hits) == 5
    for hit in hits:
        assert set(hit) == {"id", "profile", "score", "instr"}
        assert isinstance(hit["id"], str)
        assert hit["profile"] == "p1280"
        assert isinstance(hit["score"], int) and not isinstance(hit["score"], bool)
        assert isinstance(hit["instr"], int) and not isinstance(hit["instr"], bool)
    order = [(-hit["score"], hit["id"]) for hit in hits]
    assert order == sorted(order)


def test_score_floor_narrows_result():
    lines = make_lines(23, 80)
    items = parse_reference(lines)
    state = pipeline.build(lines)
    for spec in (
        {"tier": "p960", "min_score": 550, "limit": 4},
        {"tier": "p1600", "min_score": 400, "limit": 3},
        {"tier": "p360", "min_score": 250, "limit": 6},
    ):
        got = [hit["id"] for hit in pipeline.plan(state, spec)["hits"]]
        want = [hit["id"] for hit in reference_hits(items, spec)]
        assert got == want, spec


def test_serialized_payload_roundtrips():
    lines = make_lines(24, 60) + bad_lines()
    items = parse_reference(lines)
    state = pipeline.build(lines)
    data = index.serialize(state["index"])
    assert isinstance(data, bytes) and data
    restored = index.deserialize(data)
    assert index.serialize(restored) == data
    for spec in (
        {"tier": "p640", "min_score": 400, "limit": 4},
        {"tier": "p1280", "min_score": 550, "limit": 2},
        {"tier": "p1600", "min_score": 250, "limit": 6},
    ):
        from_copy = query.run(restored, cache.Cache(8), spec)
        assert [hit["id"] for hit in from_copy] == [
            hit["id"] for hit in reference_hits(items, spec)
        ], spec


def test_summary_schema_and_rendered_text():
    lines = make_lines(25, 50)
    state = pipeline.build(lines)
    assert pipeline.plan(state, {"tier": "p640", "min_score": 400, "limit": 3})["ok"] is True
    report = pipeline.summarize(state)
    expected = {
        "clips",
        "rejected",
        "reject_reasons",
        "total",
        "indexed",
        "jobs",
        "hits",
        "cache_hits",
        "cache_misses",
        "top_stages",
        "version",
    }
    assert set(report) == expected
    assert report["version"] == "1"
    assert report["jobs"] == 1
    assert report["clips"] == 50
    rendered = pipeline.text(state)
    parsed = json.loads(rendered)
    assert parsed == report
    assert parsed["top_stages"]
    for entry in parsed["top_stages"]:
        assert isinstance(entry, list) and len(entry) == 2
        assert isinstance(entry[0], str) and isinstance(entry[1], int)
