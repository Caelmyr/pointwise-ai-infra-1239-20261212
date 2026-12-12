"""Ledger contracts: hash-chained, append-only audit entries."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """One append-only audit record.

    Each entry's hash commits to the previous entry's hash, so any
    retroactive edit breaks every subsequent link and is detected by
    :meth:`fillguard.ledger.service.Ledger.verify_chain`.
    """

    seq: int
    entry_id: str
    prev_hash: str
    event: str
    payload: dict
    entry_hash: str
    created_at: str

    def to_dict(self) -> dict:
        return {
            "seq": self.seq,
            "entry_id": self.entry_id,
            "prev_hash": self.prev_hash,
            "event": self.event,
            "payload": self.payload,
            "entry_hash": self.entry_hash,
            "created_at": self.created_at,
        }

    @classmethod
    def from_row(cls, row) -> "LedgerEntry":
        import json

        return cls(
            seq=row["seq"],
            entry_id=row["entry_id"],
            prev_hash=row["prev_hash"],
            event=row["event"],
            payload=json.loads(row["payload"]),
            entry_hash=row["entry_hash"],
            created_at=row["created_at"],
        )


GENESIS_HASH = "0" * 64
