import unittest

from fillguard.errors import ValidationError
from fillguard.tare.contracts import Tare, ZeroDrift
from fillguard.tare.service import TareService


class TestTare(unittest.TestCase):
    def setUp(self):
        self.tare = Tare(100)
        self.drift = ZeroDrift(-5)

    def test_tare_subtraction_only(self):
        # 1000/1002/999 with tare 100 -> 900/902/899 (the incident numbers).
        self.assertEqual(
            [TareService.remove_tare(g, self.tare) for g in (1000, 1002, 999)],
            [900, 902, 899],
        )

    def test_zero_correction_only(self):
        # drift -5 -> correction +5; 900/902/899 -> 905/907/904.
        self.assertEqual(
            [
                TareService.apply_zero_correction(n, self.drift)
                for n in (900, 902, 899)
            ],
            [905, 907, 904],
        )

    def test_drift_correction_is_opposite_sign(self):
        self.assertEqual(ZeroDrift(-5).correction(), 5)
        self.assertEqual(ZeroDrift(3).correction(), -3)
        self.assertEqual(ZeroDrift(0).correction(), 0)

    def test_tare_and_drift_cannot_be_mixed(self):
        with self.assertRaises(TypeError):
            TareService.remove_tare(1000, self.drift)  # drift where tare belongs
        with self.assertRaises(TypeError):
            TareService.apply_zero_correction(900, self.tare)  # tare where drift belongs

    def test_tare_validation(self):
        with self.assertRaises(ValueError):
            Tare(-1)
        with self.assertRaises(TypeError):
            Tare(1.5)
        with self.assertRaises(TypeError):
            Tare(True)

    def test_drift_validation(self):
        ZeroDrift(0)  # zero is valid
        with self.assertRaises(TypeError):
            ZeroDrift(1.0)

    def test_non_positive_net_after_tare_rejected(self):
        with self.assertRaises(ValidationError):
            TareService.remove_tare(50, Tare(100))

    def test_contracts_roundtrip(self):
        self.assertEqual(Tare.from_dict(self.tare.to_dict()), self.tare)
        self.assertEqual(ZeroDrift.from_dict(self.drift.to_dict()), self.drift)
