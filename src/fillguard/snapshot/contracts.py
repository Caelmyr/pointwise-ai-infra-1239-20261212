"""Snapshot contracts: frozen, fingerprinted batch evidence."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Canonical evidence of a batch evaluation.

    ``snapshot_id`` is the SHA-256 hex digest of the canonical JSON of
    ``payload``.  Because the serialization is canonical (sorted keys, no
    whitespace, stable tuple/list ordering), the same payload always yields
    the same id on every machine and every Python process.
    """

    snapshot_id: str
    payload: dict

    def to_dict(self) -> dict:
        return {"snapshot_id": self.snapshot_id, "payload": self.payload}

    @classmethod
    def from_dict(cls, data: dict) -> "Snapshot":
        return cls(snapshot_id=data["snapshot_id"], payload=dict(data["payload"]))
