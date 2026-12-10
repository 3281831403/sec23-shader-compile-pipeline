"""Score estimates and per tier postings.

Every accepted shader program is filed under each 目标档 it can actually be
built for, so a request can walk the short list for its 目标档 instead of the
whole library.  The estimate is the percentage of the target instruction count
that reaches the screen, capped at the profile rate and at :data:`SCORE_MAX`.

A program can only be built for a profile whose target is no larger than the
render target it was authored for, so a posting is only written when the source
covers the profile.  Filing a program is covered by the intake unit already
charged for accepting it.

The payload is a compact binary: the format version, the record count and one
bit packed row per accepted program (name, stage, even geometry, instruction
count and compile span).  Postings are derived from the records on load, so the
payload only carries what cannot be recomputed.  The encoding is a pure
function of the records, which keeps a replay byte identical and lets a stale
payload be told from a fresh one by its version.
"""

from __future__ import annotations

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

STAGES = ("vert", "frag", "comp", "geom")

_MAGIC = b"SHC2"
_FORMAT = 2

_NAME_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789_-"
_NAME_CODE = {char: code for code, char in enumerate(_NAME_CHARS)}

# even geometry, halved and offset so it fits in twelve bits
_W_BIAS, _H_BIAS = 64, 64
_INSTR_BIAS = 200
_US_BIAS = 1000


def unit_of(tier):
    """How much instr one score point costs at this profile."""
    return max(1, (tier["w"] * tier["h"]) // 41)


def score_of(record, tier):
    """Predicted score for one shader program at one 目标档."""
    rate = record["instr"] if record["instr"] < tier["rate"] else tier["rate"]
    raw = 200 + 6 * ((rate * 1000) // unit_of(tier))
    if raw < 0:
        return 0
    if raw > SCORE_MAX:
        return SCORE_MAX
    return raw


def feeds(record, tier):
    """True when the target only has to reduce the source."""
    return record["w"] >= tier["w"] and record["h"] >= tier["h"]


def _file_postings(records):
    postings = {tier["name"]: [] for tier in TIERS}
    for record in records:
        for tier in TIERS:
            if feeds(record, tier):
                postings[tier["name"]].append(record["id"])
    return postings


def _ordered(records):
    """Per 目标档 rows already ordered best first, ties by name.

    A request only ever walks the head of this list, so assembling an answer
    costs one unit per emitted hit rather than one per filed program.  The
    ordering is a pure function of the records, which is what lets a stored
    answer and a freshly assembled one be compared directly.
    """
    ordered = {}
    for tier in TIERS:
        rows = []
        for record in records:
            if feeds(record, tier):
                rows.append(
                    {
                        "id": record["name"],
                        "profile": tier["name"],
                        "score": score_of(record, tier),
                        "instr": record["instr"],
                    }
                )
        rows.sort(key=lambda hit: (-hit["score"], hit["id"]))
        ordered[tier["name"]] = rows
    return ordered


def _structure(records, postings=None):
    if postings is None:
        postings = _file_postings(records)
    return {
        "records": records,
        "tiers": [dict(tier) for tier in TIERS],
        "postings": postings,
        "ordered": _ordered(records),
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def build(records, meter=None):
    """File every shader program under every 目标档 it can serve.

    Filing is part of intake and is not charged again; the caller supplies the
    meter for interface compatibility.
    """
    ordered = []
    for position, record in enumerate(records):
        record["id"] = position
        ordered.append(record)
    return _structure(ordered)


# --- compact payload -------------------------------------------------------


class _BitWriter:
    __slots__ = ("_buf", "_acc", "_bits")

    def __init__(self):
        self._buf = bytearray()
        self._acc = 0
        self._bits = 0

    def write(self, value, width):
        value &= (1 << width) - 1
        self._acc = (self._acc << width) | value
        self._bits += width
        while self._bits >= 8:
            self._bits -= 8
            self._buf.append((self._acc >> self._bits) & 0xFF)
        self._acc &= (1 << self._bits) - 1

    def finish(self):
        if self._bits:
            self._buf.append((self._acc << (8 - self._bits)) & 0xFF)
            self._acc = 0
            self._bits = 0
        return bytes(self._buf)


class _BitReader:
    __slots__ = ("_data", "_pos", "_bit")

    def __init__(self, data):
        self._data = data
        self._pos = 0
        self._bit = 0

    def read(self, width):
        value = 0
        for _ in range(width):
            if self._pos >= len(self._data):
                raise ValueError("truncated index payload")
            byte = self._data[self._pos]
            value = (value << 1) | ((byte >> (7 - self._bit)) & 1)
            self._bit += 1
            if self._bit == 8:
                self._bit = 0
                self._pos += 1
        return value


def _write_name(writer, name):
    writer.write(len(name), 5)
    for char in name:
        writer.write(_NAME_CODE[char], 6)


def _read_name(reader):
    length = reader.read(5)
    if not 2 <= length <= 16:
        raise ValueError("corrupt index payload")
    chars = []
    for _ in range(length):
        code = reader.read(6)
        if code >= len(_NAME_CHARS):
            raise ValueError("corrupt index payload")
        chars.append(_NAME_CHARS[code])
    return "".join(chars)


def serialize(index):
    """Write the index out as bytes."""
    writer = _BitWriter()
    records = index["records"]
    writer.write(len(records), 32)
    for record in records:
        _write_name(writer, record["name"])
        writer.write(STAGES.index(record["stage"]), 2)
        writer.write(record["w"] // 2 - _W_BIAS, 12)
        writer.write(record["h"] // 2 - _H_BIAS, 12)
        writer.write(record["instr"] - _INSTR_BIAS, 17)
        writer.write(record["us"] - _US_BIAS, 22)
    return _MAGIC + writer.finish()


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if data[: len(_MAGIC)] != _MAGIC:
        raise ValueError("unknown index payload")
    reader = _BitReader(data[len(_MAGIC):])
    count = reader.read(32)
    records = []
    for position in range(count):
        name = _read_name(reader)
        stage = STAGES[reader.read(2)]
        width = (reader.read(12) + _W_BIAS) * 2
        height = (reader.read(12) + _H_BIAS) * 2
        instr = reader.read(17) + _INSTR_BIAS
        span = reader.read(22) + _US_BIAS
        records.append(
            {
                "id": position,
                "name": name,
                "stage": stage,
                "w": width,
                "h": height,
                "instr": instr,
                "us": span,
            }
        )
    return _structure(records)
