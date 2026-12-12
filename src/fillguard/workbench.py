"""Workbench: the transactional orchestration facade over all services.

Every state change follows the same pattern:

1. validate input with a domain service;
2. open one SQLite IMMEDIATE transaction;
3. append a hash-chained ledger entry *and* update the derived state tables
   inside that same transaction (all-or-nothing, and the ledger stays a
   truthful audit trail);
4. return the new domain object.

Reopening a Ledger runs ``verify_chain`` first, so a tampered database
refuses to serve rather than silently continuing.
"""

import hashlib

from fillguard.errors import StateConflictError, ValidationError, VoucherError
from fillguard.intake.service import IntakeService
from fillguard.ledger.service import Ledger
from fillguard.net.service import NetService
from fillguard.release.contracts import Policy, VoucherStatus
from fillguard.release.service import ReleaseService
from fillguard.snapshot.service import SnapshotService
from fillguard.tare.contracts import Tare, ZeroDrift

CONFIG_KEY = "line_config"


class Workbench:
    def __init__(self, db):
        self.ledger = Ledger(db)

    def close(self) -> None:
        self.ledger.close()

    # ------------------------------------------------------------ config
    def configure(self, data: dict) -> dict:
        tare = int(data["tare"])
        drift = int(data.get("zero_drift", 0))
        target = int(data["target"])
        if tare < 0 or target <= 0:
            raise ValidationError("tare must be >= 0 and target > 0")

        existing = self.ledger.get_kv(CONFIG_KEY)
        if existing is not None and self.ledger.list_batches():
            # Calibration belongs to a batch's own snapshot; changing the
            # line configuration mid-stream would mix evidence.
            raise StateConflictError(
                "line already has batches; configuration is frozen"
            )
        config = {"tare": tare, "zero_drift": drift, "target": target}
        with self.ledger.transaction() as cur:
            self.ledger.set_kv(cur, CONFIG_KEY, config)
            self.ledger._append(cur, "line.configured", config)
        return {"status": "configured", "config": config}

    def _config(self) -> dict:
        config = self.ledger.get_kv(CONFIG_KEY)
        if config is None:
            raise StateConflictError("line is not configured")
        return config

    def _services(self, config: dict):
        tare = Tare(config["tare"])
        drift = ZeroDrift(config["zero_drift"])
        return tare, drift, NetService(tare, drift)

    # ------------------------------------------------------------ upload
    def upload(self, data: dict) -> dict:
        config = self._config()
        batch_id = str(data["batch_id"])
        gross = data["gross"]
        target = int(data.get("target", config["target"]))

        if self.ledger.get_batch(batch_id) is not None:
            raise StateConflictError(f"batch {batch_id} already exists")

        intake = IntakeService.intake(batch_id, gross)
        _, _, net_service = self._services(config)
        net_batch = net_service.evaluate(intake, target)
        snapshot = SnapshotService.capture(net_batch)
        SnapshotService.verify(snapshot)

        with self.ledger.transaction() as cur:
            self.ledger.upsert_batch(cur, batch_id, "uploaded", target)
            self.ledger.save_snapshot(cur, snapshot)
            self.ledger._append(
                cur,
                "batch.uploaded",
                {"batch_id": batch_id, "snapshot_id": snapshot.snapshot_id},
            )
        return {
            "status": "uploaded",
            "batch_id": batch_id,
            "snapshot": snapshot.to_dict(),
            "net": net_batch.to_dict(),
        }

    # ----------------------------------------------------------- release
    def release(self, data: dict) -> dict:
        """Default policy is settled-lock; reopen-zero needs explicit opt-in."""
        policy = data.get("policy", Policy.SETTLED_LOCK.value)
        if policy not in (p.value for p in Policy):
            raise ValidationError(f"unknown policy {policy!r}")
        if policy == Policy.REOPEN_ZERO.value and not data.get("allow_reopen"):
            raise VoucherError(
                "reopen-zero requires allow_reopen=true; settled-lock is the"
                " supported default (keep old release, compensate next batch)"
            )
        return (
            self._release_settled(data)
            if policy == Policy.SETTLED_LOCK.value
            else self._release_reopen(data)
        )

    def _release_settled(self, data: dict) -> dict:
        config = self._config()
        batch_id = str(data["batch_id"])
        published_view = data.get("published_view", "naive")
        batch = self.ledger.get_batch(batch_id)
        if batch is None:
            raise StateConflictError(f"unknown batch {batch_id}")
        if batch["state"] == "released":
            raise VoucherError(f"batch {batch_id} is already released")

        snapshot_id = data.get("snapshot_id") or self._latest_snapshot_id(batch_id)
        snapshot = self.ledger.get_snapshot(snapshot_id)
        if snapshot is None:
            raise StateConflictError("snapshot not found")
        SnapshotService.verify(snapshot)

        voucher = ReleaseService.settle(snapshot, published_view=published_view)
        # Structural binding check before anything is persisted.
        ReleaseService.bind(voucher, snapshot)
        ReleaseService.verify(voucher)

        # The bias carried into next batch: only a release that declared the
        # uncorrected (naive) view has a residual bias.  A corrected release
        # already states the true net weight and needs no compensation.
        bias = (
            snapshot.payload["totals"]["naive_bias"]
            if published_view == "naive"
            else 0
        )
        comp = None
        with self.ledger.transaction() as cur:
            self.ledger.save_voucher(cur, voucher)
            self.ledger.upsert_batch(cur, batch_id, "released", batch["target"])
            if bias != 0:
                comp = {
                    "compensation_id": "comp-"
                    + hashlib.sha256(
                        (batch_id + voucher.voucher_id).encode()
                    ).hexdigest()[:16],
                    "source_batch_id": batch_id,
                    "target_batch_id": None,
                    "amount": bias,
                    "status": "open",
                    "settled_at": None,
                }
                self.ledger.create_compensation(cur, comp)
            self.ledger._append(
                cur,
                "batch.released",
                {
                    "batch_id": batch_id,
                    "voucher_id": voucher.voucher_id,
                    "snapshot_id": snapshot.snapshot_id,
                    "policy": voucher.policy,
                    "status": voucher.status,
                    "compensation": comp,
                },
            )
        return {
            "status": "released",
            "policy": voucher.policy,
            "voucher": voucher.to_dict(),
            "compensation": comp,
            "line_config": config,
        }

    def _release_reopen(self, data: dict) -> dict:
        batch_id = str(data["batch_id"])
        old_vouchers = self.ledger.vouchers_for_batch(batch_id)
        active = [
            v for v in old_vouchers
            if v.status == VoucherStatus.SETTLED_LOCK.value
        ]
        if not active:
            raise VoucherError(f"no settled-locked voucher for batch {batch_id}")
        old = active[0]

        snapshot = self.ledger.get_snapshot(old.snapshot_id)
        SnapshotService.verify(snapshot)
        retired, replacement = ReleaseService.supersede(
            old,
            snapshot,
            allow_reopen=bool(data.get("allow_reopen")),
            reason=str(data.get("reason", "zero-drift correction")),
        )
        ReleaseService.bind(replacement, snapshot)
        ReleaseService.verify(replacement)

        with self.ledger.transaction() as cur:
            self.ledger.save_voucher(cur, retired)
            self.ledger.save_voucher(cur, replacement)
            # Any open compensation from the old release is closed: the
            # replacement now declares corrected weights directly.
            for comp in self.ledger.list_compensations():
                if (
                    comp["source_batch_id"] == batch_id
                    and comp["status"] == "open"
                ):
                    self.ledger.update_compensation(
                        cur,
                        comp["compensation_id"],
                        batch_id,
                        "cancelled-by-reopen",
                        self.ledger._utcnow(),
                    )
            self.ledger._append(
                cur,
                "batch.reopened",
                {
                    "batch_id": batch_id,
                    "retired_voucher_id": retired.voucher_id,
                    "replacement_voucher_id": replacement.voucher_id,
                    "policy": Policy.REOPEN_ZERO.value,
                },
            )
        return {
            "status": "reopened",
            "policy": Policy.REOPEN_ZERO.value,
            "retired_voucher": retired.to_dict(),
            "replacement_voucher": replacement.to_dict(),
        }

    # ----------------------------------------------------------- snapshot
    def get_snapshot(self, data: dict) -> dict:
        snapshot = self.ledger.get_snapshot(str(data["snapshot_id"]))
        if snapshot is None:
            raise StateConflictError("snapshot not found")
        SnapshotService.verify(snapshot)
        return {"status": "ok", "snapshot": snapshot.to_dict()}

    def _latest_snapshot_id(self, batch_id: str) -> str:
        row = self.ledger.conn.execute(
            "SELECT snapshot_id FROM snapshots WHERE batch_id=? LIMIT 1",
            (batch_id,),
        ).fetchone()
        if row is None:
            raise StateConflictError(f"no snapshot for batch {batch_id}")
        return row["snapshot_id"]

    # ------------------------------------------------------- compensation
    def settle_compensation(self, data: dict) -> dict:
        """Attach the open compensation balance to the next batch's voucher."""
        target_batch_id = str(data["batch_id"])
        batch = self.ledger.get_batch(target_batch_id)
        if batch is None or batch["state"] != "released":
            raise StateConflictError(
                f"batch {target_batch_id} must be released before compensation"
            )
        open_comps = [
            c
            for c in self.ledger.list_compensations()
            if c["status"] == "open" and c["source_batch_id"] != target_batch_id
        ]
        if not open_comps:
            return {"status": "no-open-compensation", "compensations": []}

        settled = []
        with self.ledger.transaction() as cur:
            for comp in open_comps:
                self.ledger.update_compensation(
                    cur,
                    comp["compensation_id"],
                    target_batch_id,
                    "settled",
                    self.ledger._utcnow(),
                )
                settled.append({**comp, "target_batch_id": target_batch_id,
                                "status": "settled"})
            self.ledger._append(
                cur,
                "compensation.settled",
                {"target_batch_id": target_batch_id, "items": settled},
            )
        return {
            "status": "settled",
            "target_batch_id": target_batch_id,
            "compensations": settled,
            "total_amount": sum(c["amount"] for c in settled),
        }

    # -------------------------------------------------------------- views
    def status(self, _data=None) -> dict:
        return {
            "status": "ok",
            "config": self.ledger.get_kv(CONFIG_KEY),
            "batches": self.ledger.list_batches(),
            "vouchers": [
                v.to_dict()
                for row in self.ledger.conn.execute(
                    "SELECT voucher_id FROM vouchers ORDER BY rowid"
                ).fetchall()
                for v in [self.ledger.get_voucher(row["voucher_id"])]
            ],
            "compensations": self.ledger.list_compensations(),
            "chain": self.ledger.verify_chain(),
        }

    def audit(self, _data=None) -> dict:
        return {"status": "ok", "entries": [e.to_dict() for e in self.ledger.entries()]}

    def verify(self, _data=None) -> dict:
        return {"status": "ok", "chain": self.ledger.verify_chain()}

    # ------------------------------------------------------------ dispatch
    def execute(self, action: str, data: dict | None = None) -> dict:
        data = data or {}
        handlers = {
            "configure": self.configure,
            "upload": self.upload,
            "release": self.release,
            "snapshot": self.get_snapshot,
            "settle_compensation": self.settle_compensation,
            "status": self.status,
            "audit": self.audit,
            "verify": self.verify,
        }
        if action not in handlers:
            raise ValidationError(f"unknown action {action!r}")
        return handlers[action](data)
