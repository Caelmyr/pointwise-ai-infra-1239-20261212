"""Release contracts: batch vouchers and the two release policies."""

from dataclasses import dataclass
from enum import Enum


class Policy(str, Enum):
    """How a published batch is handled once a calibration error is found."""

    SETTLED_LOCK = "settled-lock"
    """Old release stays valid and immutable; the bias is compensated next batch."""

    REOPEN_ZERO = "reopen-zero"
    """Old release is superseded by a replacement voucher (emergency only)."""


class VoucherStatus(str, Enum):
    SETTLED_LOCK = "settled-locked"
    SUPERSEDED = "superseded"
    REPLACEMENT = "replacement"


@dataclass(frozen=True, slots=True)
class Voucher:
    """An immutable release certificate bound to one batch snapshot."""

    voucher_id: str
    batch_id: str
    snapshot_id: str
    policy: str
    status: str
    payload: dict

    def to_dict(self) -> dict:
        return {
            "voucher_id": self.voucher_id,
            "batch_id": self.batch_id,
            "snapshot_id": self.snapshot_id,
            "policy": self.policy,
            "status": self.status,
            "payload": self.payload,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Voucher":
        return cls(
            voucher_id=data["voucher_id"],
            batch_id=data["batch_id"],
            snapshot_id=data["snapshot_id"],
            policy=data["policy"],
            status=data["status"],
            payload=dict(data["payload"]),
        )
