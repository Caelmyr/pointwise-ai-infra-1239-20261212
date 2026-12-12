import unittest

from fillguard.coverage.service import CoverageService, temp_db
from fillguard.intake.service import IntakeService
from fillguard.net.service import NetService
from fillguard.tare.contracts import Tare, ZeroDrift
from fillguard.workbench import Workbench


class TestCoverageChecks(unittest.TestCase):
    def setUp(self):
        self.tare = Tare(100)
        self.drift = ZeroDrift(-5)
        self.service = NetService(self.tare, self.drift)
        intake = IntakeService.intake("B1", [1000, 1002, 999])
        self.net_batch = self.service.evaluate(intake, target=905)
        self.path = temp_db()
        self.wb = Workbench(self.path)
        self.wb.configure({"tare": 100, "zero_drift": -5, "target": 905})
        self.wb.upload({"batch_id": "B1", "gross": [1000, 1002, 999]})
        self.wb.release({"batch_id": "B1"})

    def tearDown(self):
        self.wb.close()

    def test_conservation_check_passes(self):
        check = CoverageService.check_conservation([self.net_batch])
        self.assertTrue(check["ok"], check)
        self.assertEqual(check["detail"]["batches_checked"], 1)

    def test_tare_zero_separation_check(self):
        check = CoverageService.check_tare_zero_separate(self.tare, self.drift)
        self.assertTrue(check["ok"], check)
        self.assertTrue(check["detail"]["type_confusion_rejected"])

    def test_voucher_binding_check(self):
        check = CoverageService.check_voucher_binding(self.wb.ledger)
        self.assertTrue(check["ok"], check)
        self.assertEqual(check["detail"]["vouchers_checked"], 1)

    def test_restart_state_check(self):
        check = CoverageService.check_restart_state(self.wb, self.path)
        self.assertTrue(check["ok"], check)
        self.assertTrue(check["detail"]["state_reproduced"])

    def test_conservation_check_fails_loudly_on_bad_batch(self):
        from fillguard.net.contracts import NetBatch

        broken = NetBatch(
            batch_id="X",
            tare=100,
            zero_drift=-5,
            target=905,
            samples=tuple(list(self.net_batch.samples[:-1]) + [
                # Tampered sample that breaks the partition.
                type(self.net_batch.samples[0])(
                    seq=2, gross=999, naive_net=899, corrected_net=900
                )
            ]),
        )
        check = CoverageService.check_conservation([broken])
        self.assertFalse(check["ok"])
        self.assertIn("error", check["detail"])
