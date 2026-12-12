import unittest

from fillguard.errors import IntegrityError
from fillguard.intake.service import IntakeService
from fillguard.net.contracts import NetBatch, NetSample
from fillguard.net.service import NetService
from fillguard.tare.contracts import Tare, ZeroDrift


class TestNet(unittest.TestCase):
    def setUp(self):
        self.tare = Tare(100)
        self.drift = ZeroDrift(-5)
        self.service = NetService(self.tare, self.drift)
        self.intake = IntakeService.intake("B1", [1000, 1002, 999])
        self.batch = self.service.evaluate(self.intake, target=905)

    def test_incident_numbers_exact(self):
        self.assertEqual(self.batch.naive_values(), (900, 902, 899))
        self.assertEqual(self.batch.corrected_values(), (905, 907, 904))

    def test_partition_conservation_per_sample(self):
        # gross == tare + zero_drift + corrected_net for every sample
        for sample in self.batch.samples:
            self.assertEqual(
                sample.gross,
                self.batch.tare + self.batch.zero_drift + sample.corrected_net,
            )
            self.assertEqual(sample.naive_net, sample.gross - self.batch.tare)
            self.assertEqual(
                sample.corrected_net,
                sample.naive_net - self.batch.zero_drift,
            )

    def test_batch_total_conservation(self):
        totals = self.batch.totals()
        self.assertEqual(totals["gross_total"], 3001)
        self.assertEqual(totals["naive_total"], 2701)
        self.assertEqual(totals["corrected_total"], 2716)
        # bias is exactly n * (-drift) = 3 * 5 = 15
        self.assertEqual(totals["naive_bias"], 15)
        self.assertEqual(
            totals["gross_total"],
            100 * 3 + (-5) * 3 + totals["corrected_total"],
        )

    def test_positive_drift_sign_invariant(self):
        svc = NetService(Tare(100), ZeroDrift(4))
        batch = svc.evaluate(IntakeService.intake("B2", [1100]), target=996)
        sample = batch.samples[0]
        self.assertEqual(sample.naive_net, 1000)
        self.assertEqual(sample.corrected_net, 996)  # positive drift overstates
        self.assertEqual(1100, 100 + 4 + 996)
        self.assertEqual(batch.totals()["naive_bias"], -4)

    def test_broken_partition_is_detected(self):
        good = NetSample(0, 1000, 900, 905)
        bad = NetSample(0, 1000, 900, 906)  # no longer sums to gross
        with self.assertRaises(IntegrityError):
            self.service.assert_partition(bad.gross, bad.corrected_net)
        self.service.assert_partition(good.gross, good.corrected_net)

    def test_requires_distinct_calibration_types(self):
        with self.assertRaises(TypeError):
            NetService(Tare(100), Tare(100))
        with self.assertRaises(TypeError):
            NetService(ZeroDrift(-5), ZeroDrift(-5))

    def test_dict_roundtrip(self):
        self.assertEqual(NetBatch.from_dict(self.batch.to_dict()), self.batch)
