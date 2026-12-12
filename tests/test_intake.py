import unittest

from fillguard.errors import ValidationError
from fillguard.intake.contracts import IntakeBatch, Reading
from fillguard.intake.service import IntakeService


class TestIntake(unittest.TestCase):
    def test_intake_preserves_order_and_values(self):
        batch = IntakeService.intake("B1", [1000, 1002, 999])
        self.assertIsInstance(batch, IntakeBatch)
        self.assertEqual(batch.gross_values(), (1000, 1002, 999))
        self.assertEqual(
            batch.readings,
            (Reading(0, 1000), Reading(1, 1002), Reading(2, 999)),
        )

    def test_roundtrip_dict(self):
        batch = IntakeService.intake("B1", [1000])
        self.assertEqual(IntakeBatch.from_dict(batch.to_dict()), batch)

    def test_rejects_empty_batch_id(self):
        with self.assertRaises(ValidationError):
            IntakeService.intake("  ", [1000])

    def test_rejects_empty_and_non_sequence(self):
        with self.assertRaises(ValidationError):
            IntakeService.intake("B1", [])
        with self.assertRaises(ValidationError):
            IntakeService.intake("B1", None)

    def test_rejects_non_integer_and_bool(self):
        with self.assertRaises(ValidationError):
            IntakeService.intake("B1", [999.5])
        with self.assertRaises(ValidationError):
            IntakeService.intake("B1", [True])

    def test_rejects_non_positive_gross(self):
        with self.assertRaises(ValidationError):
            IntakeService.intake("B1", [0])
        with self.assertRaises(ValidationError):
            IntakeService.intake("B1", [-1])
