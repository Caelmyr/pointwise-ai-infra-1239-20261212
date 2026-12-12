"""Tare/zero contracts.

The tare (container weight) and the scale's zero drift are physically
different quantities and must never be folded into one value.  They are
modelled as two distinct frozen types so that a type confusion is a
programming error rather than a silent arithmetic bug.
"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class Tare:
    """Container/packaging weight in scale units.

    A tare is a property of the package and is always subtracted from the
    gross reading.
    """

    value: int

    def __post_init__(self):
        if isinstance(self.value, bool) or not isinstance(self.value, int):
            raise TypeError("tare value must be an integer")
        if self.value < 0:
            raise ValueError("tare must be non-negative")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Tare":
        return cls(value=int(data["value"]))


@dataclass(frozen=True, slots=True)
class ZeroDrift:
    """Signed zero-point drift of the scale in scale units.

    ``drift == -5`` means an empty scale reads five units low, so every
    measured reading is understated by five; correcting net weight adds the
    opposite sign.  A drift is *not* a tare: changing the package never
    changes the drift and re-zeroing the scale never changes the tare.
    """

    value: int

    def __post_init__(self):
        if isinstance(self.value, bool) or not isinstance(self.value, int):
            raise TypeError("zero drift must be an integer")

    def correction(self) -> int:
        """Correction to add back to a reading to cancel the drift."""
        return -self.value

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ZeroDrift":
        return cls(value=int(data["value"]))
