"""着色器编译 pipeline.

Stages talk to each other through plain dicts.  The shapes below are part of the
public contract and must stay stable:

    Item = {"id": int, "name": str, "stage": str, "w": int, "h": int,
            "instr": int, "us": int}
    Hit  = {"id": str, "profile": str, "score": int, "instr": int}
    Spec = {"tier": str, "min_score": int, "limit": int}
    State = see :mod:`shcmp.pipeline`

Target profiles are the five names in the tier table, which lives in
:mod:`shcmp.index`.

Work is accounted in abstract units.  Every stage charges a unit for each item
it touches (a descriptor line, a filed shader program, a posting entry, an emitted hit).
When a caller supplies a meter the stage charges that one, otherwise it charges
a throw-away meter; that keeps the accounting free of module level state and
reproducible from run to run.
"""

__all__ = ["Meter", "__version__"]

__version__ = "1"


class Meter:
    """Accumulates abstract work units."""

    __slots__ = ("ops",)

    def __init__(self):
        self.ops = 0

    def charge(self, units=1):
        units = int(units)
        if units > 0:
            self.ops += units

    def reset(self):
        self.ops = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Meter(ops=%d)" % self.ops
