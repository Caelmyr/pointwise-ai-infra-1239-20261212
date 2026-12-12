import unittest

from fillguard.coverage.service import CoverageService, temp_db
from fillguard.diagnostics import demo, fuzz
from fillguard.errors import StateConflictError, VoucherError
from fillguard.release.contracts import Policy, VoucherStatus
from fillguard.tare.contracts import Tare, ZeroDrift
from fillguard.workbench import Workbench


class TestWorkbenchFlow(unittest.TestCase):
    def setUp(self):
        self.path = temp_db()
        self.wb = Workbench(self.path)
        self.wb.configure(
            {"tare": 100, "zero_drift": -5, "target": 905}
        )

    def tearDown(self):
        self.wb.close()

    def _release_b001(self):
        self.wb.upload({"batch_id": "B-001", "gross": [1000, 1002, 999]})
        return self.wb.release({"batch_id": "B-001", "published_view": "naive"})

    def test_full_settled_lock_incident(self):
        rel = self._release_b001()
        voucher = rel["voucher"]
        self.assertEqual(voucher["policy"], Policy.SETTLED_LOCK.value)
        self.assertEqual(voucher["status"], VoucherStatus.SETTLED_LOCK.value)
        self.assertEqual(voucher["payload"]["declared_net"], [900, 902, 899])
        self.assertEqual(voucher["payload"]["corrected_net"], [905, 907, 904])
        # bias 3 * 5 = 15 carried forward
        self.assertEqual(rel["compensation"]["amount"], 15)
        self.assertEqual(rel["compensation"]["status"], "open")

    def test_double_release_rejected(self):
        self._release_b001()
        with self.assertRaises(VoucherError):
            self.wb.release({"batch_id": "B-001"})

    def test_reopen_zero_blocked_then_explicitly_allowed(self):
        self._release_b001()
        with self.assertRaises(VoucherError):
            self.wb.release({"batch_id": "B-001", "policy": "reopen-zero"})
        result = self.wb.release(
            {
                "batch_id": "B-001",
                "policy": "reopen-zero",
                "allow_reopen": True,
            }
        )
        self.assertEqual(result["status"], "reopened")
        self.assertEqual(
            result["retired_voucher"]["status"],
            VoucherStatus.SUPERSEDED.value,
        )
        self.assertEqual(
            result["replacement_voucher"]["payload"]["declared_net"],
            [905, 907, 904],
        )

    def test_compensation_settles_on_next_batch_only(self):
        first = self._release_b001()
        self.wb.upload(
            {"batch_id": "B-002", "gross": [995, 997, 994], "target": 900}
        )
        self.wb.release({"batch_id": "B-002"})
        settled = self.wb.settle_compensation({"batch_id": "B-002"})
        # Only B-001's compensation; B-002's own open item is not self-settled.
        self.assertEqual(len(settled["compensations"]), 1)
        self.assertEqual(
            settled["compensations"][0]["compensation_id"],
            first["compensation"]["compensation_id"],
        )
        self.assertEqual(settled["total_amount"], 15)
        # A second call has nothing left to settle.
        again = self.wb.settle_compensation({"batch_id": "B-002"})
        self.assertEqual(again["status"], "no-open-compensation")

    def test_corrected_release_creates_no_compensation(self):
        self.wb.upload({"batch_id": "BC", "gross": [1000, 1002, 999]})
        rel = self.wb.release(
            {"batch_id": "BC", "published_view": "corrected"}
        )
        self.assertIsNone(rel["compensation"])
        self.assertEqual(rel["voucher"]["payload"]["declared_net"], [905, 907, 904])

    def test_configuration_frozen_after_batches(self):
        self._release_b001()
        with self.assertRaises(StateConflictError):
            self.wb.configure({"tare": 90, "zero_drift": 0, "target": 905})

    def test_restart_reproduces_state(self):
        self._release_b001()
        before = self.wb.status()
        self.wb.close()
        reopened = Workbench(self.path)
        self.assertEqual(reopened.status()["batches"], before["batches"])
        self.assertEqual(reopened.status()["vouchers"], before["vouchers"])
        self.assertEqual(
            reopened.status()["compensations"], before["compensations"]
        )
        reopened.close()

    def test_acceptance_suite_all_four_checks_pass(self):
        from fillguard.net.contracts import NetBatch

        up = self.wb.upload({"batch_id": "B-001", "gross": [1000, 1002, 999]})
        self.wb.release({"batch_id": "B-001"})
        net_batch = NetBatch.from_dict(up["net"])
        suite = CoverageService.acceptance_suite(
            net_batches=[net_batch],
            tare=Tare(100),
            drift=ZeroDrift(-5),
            workbench=self.wb,
            db_path=self.path,
        )
        names = [c["check"] for c in suite["checks"]]
        self.assertEqual(
            names,
            [
                "partition_conservation",
                "tare_zero_not_mixed",
                "voucher_binding",
                "restart_state",
            ],
        )
        self.assertTrue(suite["ok"], suite)

    def test_demo_and_fuzz_acceptance(self):
        result = demo(temp_db())
        self.assertEqual(result["decision"], Policy.SETTLED_LOCK.value)
        self.assertTrue(result["acceptance"]["ok"])
        self.assertTrue(result["reopen_zero_blocked_without_opt_in"])
        fuzz_result = fuzz(trials=25)
        self.assertEqual(fuzz_result["trials"], 25)
        self.assertEqual(len(fuzz_result["digest"]), 64)
