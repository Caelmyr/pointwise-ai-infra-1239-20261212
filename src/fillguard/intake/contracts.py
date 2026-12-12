"""Intake contracts: raw gross-weight readings as captured from the line."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class Reading:
    """One captured gross weight.

    ``seq`` is the position of the reading inside its batch (0-based).
    Gross weights are integer scale units; no tare or zero correction has
    been applied at this layer.
    """

    seq: int
    gross: int

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Reading":
        return cls(seq=int(data["seq"]), gross=int(data["gross"]))


@dataclass(frozen=True, slots=True)
class IntakeBatch:
    """An immutable group of raw readings belonging to one batch."""

    batch_id: str
    readings: tuple[Reading, ...]

    def gross_values(self) -> tuple[int, ...]:
        return tuple(r.gross for r in self.readings)

    def to_dict(self) -> dict:
        return {
            "batch_id": self.batch_id,
            "readings": [r.to_dict() for r in self.readings],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "IntakeBatch":
        return cls(
            batch_id=data["batch_id"],
            readings=tuple(Reading.from_dict(r) for r in data["readings"]),
        )
