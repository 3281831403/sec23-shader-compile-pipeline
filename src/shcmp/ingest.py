"""Intake for raw shader program descriptor lines.

A descriptor line has six pipe separated segments::

    name|stage|width|height|instr|us

Intake is strict: any line that does not split into six segments, carries an
unknown stage or a value outside the documented ranges is refused and counted
under a short rejection reason.  Accepted records are normalised (the stage is
lower cased) so every later stage only sees well formed data; rejecting a line
never touches records already accepted.

Each line is charged one unit for the split; an accepted line is charged one
more unit for normalising its six segments, so a clean line costs two units and
a refused line costs one.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("vert", "frag", "comp", "geom")
_KIND_SET = frozenset(KINDS)

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")

W_MIN, W_MAX = 128, 7680
H_MIN, H_MAX = 128, 4320
INSTR_MIN, INSTR_MAX = 200, 80000
US_MIN, US_MAX = 1000, 3600000


def clean_kind(kind):
    """Normalise a stage spelling for display."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it.  Only well formed lines become records; the ids in
    the records are relative to this call, starting at zero in acceptance order.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        parts = line.strip().split("|")
        if len(parts) != 6:
            _bump(reasons, "bad_fields")
            continue
        name, kind, w_text, h_text, rate_text, span_text = parts
        if not _NAME.match(name):
            _bump(reasons, "bad_name")
            continue
        stage = clean_kind(kind)
        if stage not in _KIND_SET:
            _bump(reasons, "bad_stage")
            continue
        if not (
            _DIGITS.match(w_text)
            and _DIGITS.match(h_text)
            and _DIGITS.match(rate_text)
            and _DIGITS.match(span_text)
        ):
            _bump(reasons, "bad_number")
            continue
        width, height = int(w_text), int(h_text)
        instr, us = int(rate_text), int(span_text)
        if width % 2 or height % 2 or not (W_MIN <= width <= W_MAX) or not (H_MIN <= height <= H_MAX):
            _bump(reasons, "bad_geometry")
            continue
        if not (INSTR_MIN <= instr <= INSTR_MAX):
            _bump(reasons, "bad_instr")
            continue
        if not (US_MIN <= us <= US_MAX):
            _bump(reasons, "bad_us")
            continue
        meter.charge(1)
        records.append(
            {
                "id": len(records),
                "name": name,
                "stage": stage,
                "w": width,
                "h": height,
                "instr": instr,
                "us": us,
            }
        )
    return records, reasons
