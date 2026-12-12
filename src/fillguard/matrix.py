"""Deterministic fill scenarios used by bench/fuzz.

Each case is ``(seq, gross, tare)``; gross and tare are integer scale
units.  The deterministic zero drift per case is derived from ``seq`` by
:func:`drift_for`, so every run reproduces exactly the same inputs.
"""

from fillguard.errors import ValidationError

TARE_CYCLE = (95, 96, 97, 98, 99, 100, 101)
DRIFT_CYCLE = (-3, -2, -1, 0, 1, 2, 3)
GROSS_BASE = 1000
CASES_COUNT = 1203


def _build_cases() -> tuple[tuple[int, int, int], ...]:
    cases = []
    for seq in range(CASES_COUNT):
        gross = GROSS_BASE + (seq % 20)
        tare = TARE_CYCLE[seq % len(TARE_CYCLE)]
        if gross <= tare:
            raise ValidationError("generated case has non-positive net weight")
        cases.append((seq, gross, tare))
    return tuple(cases)


CASES = _build_cases()


def cases() -> tuple[tuple[int, int, int], ...]:
    return CASES


def drift_for(seq: int) -> int:
    """Deterministic, reproducible zero drift for a given sequence number."""
    return DRIFT_CYCLE[seq % len(DRIFT_CYCLE)]
