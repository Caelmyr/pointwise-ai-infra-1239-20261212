"""Tare/zero service.

The two operations are deliberately separate functions on separate types:

* :meth:`TareService.remove_tare` knows only about package tare;
* :meth:`TareService.apply_zero_correction` knows only about scale drift.

No function ever accepts both concepts at once, which is the structural
guarantee behind the "tare/zero not mixed" acceptance check.
"""

from fillguard.errors import ValidationError
from fillguard.tare.contracts import Tare, ZeroDrift


class TareService:
    @staticmethod
    def remove_tare(gross: int, tare: Tare) -> int:
        if not isinstance(tare, Tare):
            raise TypeError("remove_tare requires a Tare, not a ZeroDrift")
        if isinstance(gross, bool) or not isinstance(gross, int):
            raise ValidationError("gross must be an integer")
        net = gross - tare.value
        if net <= 0:
            raise ValidationError(
                f"non-positive net weight {net} after tare {tare.value}"
            )
        return net

    @staticmethod
    def apply_zero_correction(net: int, drift: ZeroDrift) -> int:
        if not isinstance(drift, ZeroDrift):
            raise TypeError(
                "apply_zero_correction requires a ZeroDrift, not a Tare"
            )
        if isinstance(net, bool) or not isinstance(net, int):
            raise ValidationError("net must be an integer")
        return net + drift.correction()
