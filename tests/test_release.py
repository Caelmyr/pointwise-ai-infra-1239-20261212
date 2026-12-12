import unittest

from fillguard.errors import IntegrityError, VoucherError
from fillguard.intake.service import IntakeService
from fillguard.net.service import NetService
from fillguard.release.contracts import Policy, VoucherStatus
from fillguard.release.service import ReleaseService
from fillguard.snapshot.service import SnapshotService
from fillguard.tare.contracts import Tare, ZeroDrift


class TestRelease(unittest.TestCase):
    def setUp(self):
        service = NetService(Tare(100), ZeroDrift(-5))
        intake = IntakeService.intake("B1", [1000, 1002, 999])
        self.net_batch = service.evaluate(intake, target=905)
        self.snapshot = SnapshotService.capture(self.net_batch)

    def test_settled_lock_keeps_naive_declaration(self):
        voucher = ReleaseService.settle(self.snapshot)
        self.assertEqual(voucher.policy, Policy.SETTLED_LOCK.value)
        self.assertEqual(voucher.status, VoucherStatus.SETTLED_LOCK.value)
        self.assertEqual(voucher.payload["declared_net"], [900, 902, 899])
        # Corrected truth stays attached as evidence.
        self.assertEqual(voucher.payload["corrected_net"], [905, 907, 904])
        ReleaseService.verify(voucher)

    def test_voucher_is_content_addressed_and_immutable(self):
        voucher = ReleaseService.settle(self.snapshot)
        # Mutating the payload invalidates the voucher hash.
        voucher.payload["declared_net"] = [1, 2, 3]
        with self.assertRaises(IntegrityError):
            ReleaseService.verify(voucher)

    def test_voucher_binds_to_exact_snapshot(self):
        voucher = ReleaseService.settle(self.snapshot)
        ReleaseService.bind(voucher, self.snapshot)
        other = SnapshotService.capture(
            NetService(Tare(100), ZeroDrift(-5)).evaluate(
                IntakeService.intake("B2", [1000]), target=905
            )
        )
        with self.assertRaises(IntegrityError):
            ReleaseService.bind(voucher, other)

    def test_reopen_requires_explicit_opt_in(self):
        old = ReleaseService.settle(self.snapshot)
        with self.assertRaises(VoucherError):
            ReleaseService.supersede(old, self.snapshot, allow_reopen=False)

    def test_reopen_replaces_without_destroying_old_voucher(self):
        old = ReleaseService.settle(self.snapshot)
        retired, replacement = ReleaseService.supersede(
            old, self.snapshot, allow_reopen=True
        )
        self.assertEqual(retired.voucher_id, old.voucher_id)  # identity kept
        self.assertEqual(retired.status, VoucherStatus.SUPERSEDED.value)
        self.assertEqual(replacement.status, VoucherStatus.REPLACEMENT.value)
        self.assertEqual(replacement.payload["supersedes"], old.voucher_id)
        self.assertEqual(replacement.payload["declared_net"], [905, 907, 904])
        self.assertEqual(replacement.policy, Policy.REOPEN_ZERO.value)
        ReleaseService.verify(replacement)

    def test_cannot_supersede_twice(self):
        old = ReleaseService.settle(self.snapshot)
        retired, _ = ReleaseService.supersede(old, self.snapshot, allow_reopen=True)
        with self.assertRaises(VoucherError):
            ReleaseService.supersede(retired, self.snapshot, allow_reopen=True)

    def test_cannot_cross_batch_supersede(self):
        old = ReleaseService.settle(self.snapshot)
        other_snapshot = SnapshotService.capture(
            NetService(Tare(100), ZeroDrift(-5)).evaluate(
                IntakeService.intake("OTHER", [1000]), target=905
            )
        )
        with self.assertRaises(VoucherError):
            ReleaseService.supersede(
                old, other_snapshot, allow_reopen=True
            )
