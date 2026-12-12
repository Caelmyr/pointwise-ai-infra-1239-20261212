"""Net-weight contracts."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class NetSample:
    """One sample's net weight in both accounting views.

    ``naive_net`` = gross - tare (what the uncorrected scale reported).
    ``corrected_net`` = naive_net - zero_drift (the true net weight).
    """

    seq: int
    gross: int
    naive_net: int
    corrected_net: int

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "NetSample":
        return cls(
            seq=int(data["seq"]),
            gross=int(data["gross"]),
            naive_net=int(data["naive_net"]),
            corrected_net=int(data["corrected_net"]),
        )


@dataclass(frozen=True, slots=True)
class NetBatch:
    """Net weights for a whole batch plus the calibration context."""

    batch_id: str
    tare: int
    zero_drift: int
    target: int
    samples: tuple[NetSample, ...]

    def naive_values(self) -> tuple[int, ...]:
        return tuple(s.naive_net for s in self.samples)

    def corrected_values(self) -> tuple[int, ...]:
        return tuple(s.corrected_net for s in self.samples)

    def totals(self) -> dict:
        naive = sum(self.naive_values())
        corrected = sum(self.corrected_values())
        gross = sum(s.gross for s in self.samples)
        return {
            "gross_total": gross,
            "naive_total": naive,
            "corrected_total": corrected,
            "naive_bias": corrected - naive,
            "target_total": self.target * len(self.samples),
        }

    def to_dict(self) -> dict:
        return {
            "batch_id": self.batch_id,
            "tare": self.tare,
            "zero_drift": self.zero_drift,
            "target": self.target,
            "samples": [s.to_dict() for s in self.samples],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "NetBatch":
        return cls(
            batch_id=data["batch_id"],
            tare=int(data["tare"]),
            zero_drift=int(data["zero_drift"]),
            target=int(data["target"]),
            samples=tuple(NetSample.from_dict(s) for s in data["samples"]),
        )
