"""Snapshot service: canonical serialization and content fingerprints."""

import hashlib
import json

from fillguard.errors import IntegrityError
from fillguard.net.contracts import NetBatch
from fillguard.snapshot.contracts import Snapshot

CANONICAL_KW = {
    "sort_keys": True,
    "separators": (",", ":"),
    "ensure_ascii": False,
}


def canonical_json(payload: dict) -> str:
    """Deterministic JSON text used for hashing and ledger persistence."""
    return json.dumps(payload, **CANONICAL_KW)


def fingerprint(payload: dict) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


class SnapshotService:
    @staticmethod
    def capture(net_batch: NetBatch) -> Snapshot:
        payload = {
            "kind": "batch_snapshot",
            "batch_id": net_batch.batch_id,
            "tare": net_batch.tare,
            "zero_drift": net_batch.zero_drift,
            "target": net_batch.target,
            "naive_net": list(net_batch.naive_values()),
            "corrected_net": list(net_batch.corrected_values()),
            "gross": [s.gross for s in net_batch.samples],
            "totals": net_batch.totals(),
        }
        return Snapshot(snapshot_id=fingerprint(payload), payload=payload)

    @staticmethod
    def verify(snapshot: Snapshot) -> None:
        """Re-hash the payload and fail loudly on any tampering."""
        actual = fingerprint(snapshot.payload)
        if actual != snapshot.snapshot_id:
            raise IntegrityError(
                f"snapshot id mismatch: stored {snapshot.snapshot_id[:12]}... "
                f"recomputed {actual[:12]}..."
            )
