"""Release service.

Two flows, one harder to invoke than the other on purpose:

* :meth:`ReleaseService.settle` is the normal *settled-lock* flow.  The
  voucher is bound to the snapshot, the declared numbers are the ones the
  batch was actually released on (the naive, uncorrected view in this
  incident), and the corrected numbers stay attached as evidence.
* :meth:`ReleaseService.supersede` implements *reopen-zero* and requires an
  explicit ``allow_reopen=True`` opt-in.  It never mutates the old voucher:
  the old one becomes ``superseded`` and a new ``replacement`` voucher
  references it.
"""

from fillguard.errors import IntegrityError, VoucherError
from fillguard.release.contracts import Policy, Voucher, VoucherStatus
from fillguard.snapshot.contracts import Snapshot
from fillguard.snapshot.service import fingerprint


class ReleaseService:
    # ------------------------------------------------------------------ lock
    @staticmethod
    def settle(snapshot: Snapshot, *, published_view: str = "naive") -> Voucher:
        if published_view not in ("naive", "corrected"):
            raise VoucherError("published_view must be 'naive' or 'corrected'")
        body = snapshot.payload
        payload = {
            "kind": "voucher",
            "batch_id": body["batch_id"],
            "snapshot_id": snapshot.snapshot_id,
            "policy": Policy.SETTLED_LOCK.value,
            "published_view": published_view,
            "declared_net": body[f"{published_view}_net"],
            "corrected_net": body["corrected_net"],
            "naive_net": body["naive_net"],
            "target": body["target"],
            "totals": body["totals"],
            "compensation": None,
            "supersedes": None,
        }
        return Voucher(
            voucher_id=fingerprint(payload),
            batch_id=body["batch_id"],
            snapshot_id=snapshot.snapshot_id,
            policy=Policy.SETTLED_LOCK.value,
            status=VoucherStatus.SETTLED_LOCK.value,
            payload=payload,
        )

    # -------------------------------------------------------------- reopen
    @staticmethod
    def supersede(
        old: Voucher,
        snapshot: Snapshot,
        *,
        allow_reopen: bool,
        reason: str = "zero-drift correction",
    ) -> tuple[Voucher, Voucher]:
        if not allow_reopen:
            raise VoucherError(
                "reopen-zero is disabled by default; pass allow_reopen=True"
            )
        if old.batch_id != snapshot.payload["batch_id"]:
            raise VoucherError("cannot supersede with a different batch snapshot")
        if old.status != VoucherStatus.SETTLED_LOCK.value:
            raise VoucherError("only a settled-locked voucher can be superseded")

        body = snapshot.payload
        replacement_payload = {
            "kind": "voucher",
            "batch_id": body["batch_id"],
            "snapshot_id": snapshot.snapshot_id,
            "policy": Policy.REOPEN_ZERO.value,
            "published_view": "corrected",
            "declared_net": body["corrected_net"],
            "corrected_net": body["corrected_net"],
            "naive_net": body["naive_net"],
            "target": body["target"],
            "totals": body["totals"],
            "compensation": None,
            "supersedes": old.voucher_id,
            "reason": reason,
        }
        replacement = Voucher(
            voucher_id=fingerprint(replacement_payload),
            batch_id=body["batch_id"],
            snapshot_id=snapshot.snapshot_id,
            policy=Policy.REOPEN_ZERO.value,
            status=VoucherStatus.REPLACEMENT.value,
            payload=replacement_payload,
        )
        # The old voucher keeps its identity and payload; only its status
        # changes, and that status transition is itself a ledger event.
        retired = Voucher(
            voucher_id=old.voucher_id,
            batch_id=old.batch_id,
            snapshot_id=old.snapshot_id,
            policy=old.policy,
            status=VoucherStatus.SUPERSEDED.value,
            payload=dict(old.payload),
        )
        return retired, replacement

    # ------------------------------------------------------------- binding
    @staticmethod
    def bind(voucher: Voucher, snapshot: Snapshot) -> None:
        if voucher.snapshot_id != snapshot.snapshot_id:
            raise IntegrityError(
                f"voucher {voucher.voucher_id[:12]}... is not bound to "
                f"snapshot {snapshot.snapshot_id[:12]}..."
            )
        if voucher.batch_id != snapshot.payload["batch_id"]:
            raise IntegrityError("voucher/snapshot batch_id mismatch")

    @staticmethod
    def verify(voucher: Voucher) -> None:
        if fingerprint(voucher.payload) != voucher.voucher_id:
            raise IntegrityError(
                f"voucher content hash mismatch for {voucher.voucher_id[:12]}..."
            )
