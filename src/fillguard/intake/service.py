"""Intake service: validates and groups raw gross-weight readings."""

from fillguard.errors import ValidationError
from fillguard.intake.contracts import IntakeBatch, Reading


class IntakeService:
    """Captures gross readings without applying any metrology correction."""

    @staticmethod
    def intake(batch_id: str, gross_values) -> IntakeBatch:
        if not isinstance(batch_id, str) or not batch_id.strip():
            raise ValidationError("batch_id must be a non-empty string")
        if not isinstance(gross_values, (list, tuple)) or not gross_values:
            raise ValidationError("gross values must be a non-empty sequence")

        readings = []
        for seq, gross in enumerate(gross_values):
            # bool is a subclass of int; reject it explicitly.
            if isinstance(gross, bool) or not isinstance(gross, int):
                raise ValidationError(
                    f"gross[{seq}] must be an integer number of scale units"
                )
            if gross <= 0:
                raise ValidationError(f"gross[{seq}] must be positive, got {gross}")
            readings.append(Reading(seq=seq, gross=gross))
        return IntakeBatch(batch_id=batch_id, readings=tuple(readings))
