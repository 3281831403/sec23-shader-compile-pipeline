"""Intake for raw shader program descriptor lines.

A descriptor line is six pipe separated segments::

    name|stage|width|height|instr|span

A line is kept only when every segment is well formed.  The stage tag is one of
:data:`KINDS` (any capitalisation); the name is lower case and at most sixteen
characters; width and height are even and inside the supported render sizes;
the instruction count and the compile span are inside the ranges the compiler
accepts.  Anything else is refused with a stable short code and the batch keeps
the exact same shape it would have had without that line.

A line that is refused is never allowed to reach the index, so a mangled
descriptor can neither displace an accepted program nor poison the rejection
counters.

Each line is charged one unit, and each accepted program one more for being
filed, so a normal line costs two units and a refused line one.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("vert", "frag", "comp", "geom")

W_MIN, W_MAX = 128, 7680
H_MIN, H_MAX = 128, 4320
INSTR_MIN, INSTR_MAX = 200, 80000
SPAN_MIN, SPAN_MAX = 1000, 3600000

_NAME = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
_DIGITS = re.compile(r"[0-9]{1,7}\Z")


def clean_kind(kind):
    """Normalise a stage spelling for display."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def _reject(line):
    """Return ``(reason, None)`` for a malformed line, ``(None, metadata)`` otherwise."""
    parts = line.strip().split("|")
    if len(parts) != 6:
        return "bad_fields", None
    name, kind, w_text, h_text, instr_text, span_text = parts
    if not _NAME.match(name):
        return "bad_name", None
    kind = clean_kind(kind)
    if kind not in KINDS:
        return "bad_stage", None
    if not (_DIGITS.match(w_text) and _DIGITS.match(h_text)):
        return "bad_size", None
    if not (_DIGITS.match(instr_text) and _DIGITS.match(span_text)):
        return "bad_number", None
    width, height = int(w_text), int(h_text)
    if width % 2 or height % 2:
        return "bad_size", None
    if not (W_MIN <= width <= W_MAX and H_MIN <= height <= H_MAX):
        return "bad_size", None
    instr, span = int(instr_text), int(span_text)
    if not (INSTR_MIN <= instr <= INSTR_MAX):
        return "bad_instr", None
    if not (SPAN_MIN <= span <= SPAN_MAX):
        return "bad_span", None
    return None, {
        "name": name,
        "stage": kind,
        "w": width,
        "h": height,
        "instr": instr,
        "us": span,
    }


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        code, fields = _reject(line)
        if code is not None:
            _bump(reasons, code)
            continue
        meter.charge(1)
        record = {"id": len(records)}
        record.update(fields)
        records.append(record)
    return records, reasons
