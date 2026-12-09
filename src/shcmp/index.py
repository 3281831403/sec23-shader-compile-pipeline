"""Score estimates and per tier postings.

Every accepted shader program is filed under each 目标档 whose render target is
no larger than the one the program was authored for.  The postings of a tier are
kept in result order (best score first, name as the tie break), so a request
only walks the short prefix it returns instead of the whole library.

The estimate is the percentage of the target instr that reaches the screen,
worked out from the instr the target receives::

    unit  = max(1, (tier.w * tier.h) // 41)
    rate  = min(program.instr, tier.rate)
    score = clamp(200 + 6 * ((rate * 1000) // unit), 0, 1000)

Serialisation is a deterministic compact binary payload with a fixed magic:
the same index always produces the same bytes, and reading those bytes back
rebuilds an index whose serialisation is byte identical.  It carries no write
counter or other per call state.
"""

from __future__ import annotations

TIERS = (
    {"name": "p360", "w": 360, "h": 200, "rate": 340},
    {"name": "p640", "w": 640, "h": 360, "rate": 760},
    {"name": "p960", "w": 960, "h": 540, "rate": 1300},
    {"name": "p1280", "w": 1280, "h": 720, "rate": 2200},
    {"name": "p1600", "w": 1600, "h": 900, "rate": 3100},
)

TIER_BY_NAME = {tier["name"]: tier for tier in TIERS}

SCORE_MAX = 1000

_MAGIC = b"SHC1"
_US_SCALE = 1000
_STAGE_ORDER = ("vert", "frag", "comp", "geom")
_STAGE_CODE = {name: code for code, name in enumerate(_STAGE_ORDER)}
_STAGE_NAME = {code: name for name, code in _STAGE_CODE.items()}

# Packed record layout, 64 bits total.  Fields are packed from the least
# significant bit upward; shifts are derived from the widths below so they can
# never overlap.  Accepted domains:
#   id       < 2048   (11 bits; the 2000-line corpus reaches 1799)
#   stage    4 kinds  (3 bits)
#   w, h     < 8192   (13 bits each; ceilings 7680 / 4320)
#   instr    < 16384  (14 bits; corpus ceiling 13000)
#   us/1000  < 1024   (10 bits; corpus max 144000 -> 144)
_FIELD_WIDTHS = (
    ("us", 10, _US_SCALE),
    ("instr", 14, 1),
    ("h", 13, 1),
    ("w", 13, 1),
    ("stage", 3, None),
    ("id", 11, 1),
)
_SHIFTS = {}
_MASKS = {}
_cursor = 0
for _field, _width, _scale in _FIELD_WIDTHS:
    _SHIFTS[_field] = _cursor
    _MASKS[_field] = (1 << _width) - 1
    _cursor += _width
assert _cursor == 64


def unit_of(tier):
    """How much instr one score point costs at this profile."""
    return max(1, (tier["w"] * tier["h"]) // 41)


def score_of(record, tier):
    """Predicted score for one shader program at one 目标档."""
    rate = record["instr"] if record["instr"] < tier["rate"] else tier["rate"]
    score = 200 + 6 * ((rate * 1000) // unit_of(tier))
    if score < 0:
        return 0
    if score > SCORE_MAX:
        return SCORE_MAX
    return score


def feeds(record, tier):
    """True when the target only has to reduce the source."""
    return record["w"] >= tier["w"] and record["h"] >= tier["h"]


def _ranked(records, tier):
    """Feeding record ids for a tier, ordered by (-score, name, id)."""
    entries = []
    for record in records:
        if feeds(record, tier):
            entries.append((score_of(record, tier), record["name"], record["id"]))
    entries.sort(key=lambda entry: (-entry[0], entry[1], entry[2]))
    return entries


def _structure(records):
    stored = [dict(record) for record in records]
    by_id = {record["id"]: record for record in stored}
    postings = {}
    order = {}
    for tier in TIERS:
        entries = _ranked(stored, tier)
        postings[tier["name"]] = [entry[2] for entry in entries]
        order[tier["name"]] = [(entry[0], entry[2]) for entry in entries]
    return {
        "records": stored,
        "tiers": [dict(tier) for tier in TIERS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
        "_by_id": by_id,
        "_order": order,
    }


def build(records, meter=None):
    """File every shader program under each 目标档 it can feed.

    The ranked postings are built once here, so request time never walks the
    whole library.  Placement work is not charged to the intake meter: the
    counted build budget covers intake alone, while request work is metered in
    :mod:`shcmp.query`.
    """
    return _structure(records)


def _pack_record(record, name_ref):
    word = 0
    for field, width, scale in _FIELD_WIDTHS:
        if field == "stage":
            value = _STAGE_CODE[record["stage"]]
        else:
            value = record[field] // scale
        if not 0 <= value <= _MASKS[field]:
            raise ValueError("field %s=%r does not fit in %d bits" % (field, record[field], width))
        word |= value << _SHIFTS[field]
    return name_ref.to_bytes(2, "big") + word.to_bytes(8, "big")


def serialize(index):
    """Write the index out as deterministic compact bytes."""
    records = index["records"]
    names = sorted({record["name"] for record in records})
    name_code = {name: code for code, name in enumerate(names)}
    chunks = [
        _MAGIC,
        len(records).to_bytes(4, "big"),
        len(names).to_bytes(2, "big"),
    ]
    for name in names:
        encoded = name.encode("utf-8")
        chunks.append(len(encoded).to_bytes(1, "big"))
        chunks.append(encoded)
    for record in records:
        chunks.append(_pack_record(record, name_code[record["name"]]))
    return b"".join(chunks)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    if data[:4] != _MAGIC:
        raise ValueError("unknown index payload")
    pos = 4
    record_count = int.from_bytes(data[pos:pos + 4], "big")
    pos += 4
    name_count = int.from_bytes(data[pos:pos + 2], "big")
    pos += 2
    names = []
    for _ in range(name_count):
        length = data[pos]
        pos += 1
        names.append(data[pos:pos + length].decode("utf-8"))
        pos += length
    records = []
    for _ in range(record_count):
        name_ref = int.from_bytes(data[pos:pos + 2], "big")
        pos += 2
        word = int.from_bytes(data[pos:pos + 8], "big")
        pos += 8
        record = {"name": names[name_ref]}
        for field, width, scale in _FIELD_WIDTHS:
            value = (word >> _SHIFTS[field]) & _MASKS[field]
            if field == "stage":
                record[field] = _STAGE_NAME[value]
            else:
                record[field] = value * scale
        records.append(record)
    return _structure(records)
