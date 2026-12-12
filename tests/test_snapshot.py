import unittest

from fillguard.errors import IntegrityError
from fillguard.intake.service import IntakeService
from fillguard.net.service import NetService
from fillguard.snapshot.contracts import Snapshot
from fillguard.snapshot.service import (
    SnapshotService,
    canonical_json,
    fingerprint,
)
from fillguard.tare.contracts import Tare, ZeroDrift


class TestSnapshot(unittest.TestCase):
    def setUp(self):
        service = NetService(Tare(100), ZeroDrift(-5))
        intake = IntakeService.intake("B1", [1000, 1002, 999])
        self.net_batch = service.evaluate(intake, target=905)
        self.snapshot = SnapshotService.capture(self.net_batch)

    def test_fingerprint_is_sha256_hex(self):
        self.assertEqual(len(self.snapshot.snapshot_id), 64)
        int(self.snapshot.snapshot_id, 16)  # valid hex
        self.assertEqual(
            self.snapshot.snapshot_id,
            fingerprint(self.snapshot.payload),
        )

    def test_canonical_json_is_deterministic(self):
        payload = {"b": 1, "a": [3, 2, 1], "c": {"z": 1, "y": 2}}
        self.assertEqual(canonical_json(payload), '{"a":[3,2,1],"b":1,"c":{"y":2,"z":1}}')
        # Same logical content, different insertion order -> same fingerprint.
        self.assertEqual(fingerprint(payload), fingerprint(dict(reversed(list(payload.items())))))

    def test_payload_contains_both_views(self):
        p = self.snapshot.payload
        self.assertEqual(p["naive_net"], [900, 902, 899])
        self.assertEqual(p["corrected_net"], [905, 907, 904])
        self.assertEqual(p["tare"], 100)
        self.assertEqual(p["zero_drift"], -5)

    def test_verify_detects_tampering(self):
        tampered = Snapshot(
            snapshot_id=self.snapshot.snapshot_id,
            payload={**self.snapshot.payload, "tare": 99},
        )
        with self.assertRaises(IntegrityError):
            SnapshotService.verify(tampered)
        # Untampered snapshot verifies cleanly.
        SnapshotService.verify(self.snapshot)

    def test_roundtrip(self):
        self.assertEqual(Snapshot.from_dict(self.snapshot.to_dict()), self.snapshot)
