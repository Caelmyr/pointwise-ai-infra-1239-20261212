"""Net-weight service and the partition-conservation invariant."""

from fillguard.errors import IntegrityError, ValidationError
from fillguard.intake.contracts import IntakeBatch
from fillguard.net.contracts import NetBatch, NetSample
from fillguard.tare.contracts import Tare, ZeroDrift
from fillguard.tare.service import TareService


class NetService:
    """Turns raw intake into naive and corrected net weights."""

    def __init__(self, tare: Tare, drift: ZeroDrift):
        if not isinstance(tare, Tare) or not isinstance(drift, ZeroDrift):
            raise TypeError("NetService needs a Tare and a ZeroDrift separately")
        self.tare = tare
        self.drift = drift

    def evaluate(self, intake: IntakeBatch, target: int) -> NetBatch:
        if not isinstance(intake, IntakeBatch):
            raise ValidationError("evaluate requires an IntakeBatch")
        if isinstance(target, bool) or not isinstance(target, int) or target <= 0:
            raise ValidationError("target must be a positive integer")

        samples = []
        for reading in intake.readings:
            naive = TareService.remove_tare(reading.gross, self.tare)
            corrected = TareService.apply_zero_correction(naive, self.drift)
            # Per-sample partition: gross = tare + drift + corrected net.
            self.assert_partition(reading.gross, corrected)
            samples.append(
                NetSample(
                    seq=reading.seq,
                    gross=reading.gross,
                    naive_net=naive,
                    corrected_net=corrected,
                )
            )

        batch = NetBatch(
            batch_id=intake.batch_id,
            tare=self.tare.value,
            zero_drift=self.drift.value,
            target=target,
            samples=tuple(samples),
        )
        self.assert_batch_conservation(batch)
        return batch

    def assert_partition(self, gross: int, corrected_net: int) -> None:
        """gross == tare_part + drift_part + corrected_net, no mass lost."""
        parts = self.tare.value + self.drift.value + corrected_net
        if parts != gross:
            raise IntegrityError(
                f"partition broken: tare({self.tare.value}) + "
                f"drift({self.drift.value}) + net({corrected_net}) "
                f"= {parts} != gross({gross})"
            )

    def assert_batch_conservation(self, batch: NetBatch) -> None:
        """The same invariant at batch-total granularity."""
        n = len(batch.samples)
        totals = batch.totals()
        expected = self.tare.value * n + self.drift.value * n
        if totals["gross_total"] != expected + totals["corrected_total"]:
            raise IntegrityError("batch-level partition conservation broken")
        if totals["naive_bias"] != -self.drift.value * n:
            raise IntegrityError("naive/corrected bias does not match drift")
