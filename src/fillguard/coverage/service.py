"""Acceptance coverage: the four mandatory invariants as executable checks.

1. partition conservation — gross = tare + zero drift + corrected net,
   per sample and at batch total;
2. tare/zero not mixed — distinct types and distinct ledger fields;
3. voucher binding — every voucher hash-verifies and is bound to exactly
   the snapshot it was issued from;
4. restart state — closing and reopening the database reproduces the same
   state and the hash chain still verifies.
"""

import tempfile
from pathlib import Path

from fillguard.errors import FillGuardError
from fillguard.ledger.service import Ledger
from fillguard.net.contracts import NetBatch
from fillguard.release.service import ReleaseService
from fillguard.snapshot.service import SnapshotService
from fillguard.tare.contracts import Tare, ZeroDrift
from fillguard.workbench import Workbench


def _check(name: str, fn) -> dict:
    try:
        detail = fn()
        return {"check": name, "ok": True, "detail": detail}
    except FillGuardError as exc:
        return {"check": name, "ok": False, "detail": {"error": str(exc)}}
    except (AssertionError, TypeError) as exc:
        return {"check": name, "ok": False, "detail": {"error": str(exc)}}


class CoverageService:
    # 1 ------------------------------------------------------- conservation
    @staticmethod
    def check_conservation(net_batches) -> dict:
        def run():
            results = []
            for batch in net_batches:
                n = len(batch.samples)
                for s in batch.samples:
                    # The exact split: no mass is created or hidden.
                    assert s.gross == batch.tare + batch.zero_drift + s.corrected_net
                    assert s.naive_net == s.gross - batch.tare
                    assert s.corrected_net == s.naive_net - batch.zero_drift
                totals = batch.totals()
                assert totals["gross_total"] == (
                    batch.tare * n
                    + batch.zero_drift * n
                    + totals["corrected_total"]
                )
                results.append(
                    {"batch_id": batch.batch_id, "totals": totals, "samples": n}
                )
            return {"batches_checked": len(results), "batches": results}

        return _check("partition_conservation", run)

    # 2 ------------------------------------------------- tare/zero separate
    @staticmethod
    def check_tare_zero_separate(tare: Tare, drift: ZeroDrift) -> dict:
        def run():
            # Type-level separation: feeding one where the other belongs
            # must fail, proving the concepts cannot be interchanged.
            try:
                TareServiceRef.remove_tare(1000, drift)
                raise AssertionError("Tare accepted a ZeroDrift instance")
            except TypeError:
                pass
            try:
                TareServiceRef.apply_zero_correction(900, tare)
                raise AssertionError("ZeroDrift slot accepted a Tare instance")
            except TypeError:
                pass

            # Value-level separation: the two stay independent quantities.
            assert tare.value != drift.value or tare.value == 0
            assert drift.correction() == -drift.value
            return {
                "tare": tare.to_dict(),
                "zero_drift": drift.to_dict(),
                "type_confusion_rejected": True,
            }

        return _check("tare_zero_not_mixed", run)

    # 3 ----------------------------------------------------- voucher binding
    @staticmethod
    def check_voucher_binding(ledger: Ledger) -> dict:
        def run():
            checked = []
            rows = ledger.conn.execute(
                "SELECT voucher_id FROM vouchers ORDER BY rowid"
            ).fetchall()
            for row in rows:
                voucher = ledger.get_voucher(row["voucher_id"])
                ReleaseService.verify(voucher)
                snapshot = ledger.get_snapshot(voucher.snapshot_id)
                assert snapshot is not None, "bound snapshot missing"
                SnapshotService.verify(snapshot)
                ReleaseService.bind(voucher, snapshot)
                checked.append(
                    {
                        "voucher_id": voucher.voucher_id,
                        "snapshot_id": voucher.snapshot_id,
                        "batch_id": voucher.batch_id,
                        "status": voucher.status,
                    }
                )
            return {"vouchers_checked": len(checked), "vouchers": checked}

        return _check("voucher_binding", run)

    # 4 --------------------------------------------------------- restart
    @staticmethod
    def check_restart_state(workbench: Workbench, db_path) -> dict:
        def run():
            before = workbench.status()
            workbench.close()

            reopened = Workbench(db_path)
            # Constructor already ran verify_chain; run it again explicitly.
            chain = reopened.ledger.verify_chain()
            after = reopened.status()
            assert before["batches"] == after["batches"]
            assert before["vouchers"] == after["vouchers"]
            assert before["compensations"] == after["compensations"]
            assert before["config"] == after["config"]
            return {"chain": chain, "state_reproduced": True}

        return _check("restart_state", run)

    # ------------------------------------------------------------- suite
    @classmethod
    def acceptance_suite(
        cls,
        *,
        net_batches: list[NetBatch],
        tare: Tare,
        drift: ZeroDrift,
        workbench: Workbench,
        db_path,
    ) -> dict:
        checks = [
            cls.check_conservation(net_batches),
            cls.check_tare_zero_separate(tare, drift),
            cls.check_voucher_binding(workbench.ledger),
            cls.check_restart_state(workbench, db_path),
        ]
        return {
            "ok": all(c["ok"] for c in checks),
            "checks": checks,
        }


def acceptance_suite(*, net_batches, tare, drift, workbench, db_path) -> dict:
    """Module-level entry point used by demo/fuzz and the CLI."""
    return CoverageService.acceptance_suite(
        net_batches=net_batches,
        tare=tare,
        drift=drift,
        workbench=workbench,
        db_path=db_path,
    )


# Indirect import to avoid a circular module import at package import time.
from fillguard.tare.service import TareService as TareServiceRef  # noqa: E402


def temp_db() -> str:
    """Return a fresh temporary database path for tests/fuzzing."""
    handle = tempfile.NamedTemporaryFile(prefix="fillguard-", suffix=".db", delete=False)
    path = Path(handle.name)
    handle.close()
    path.unlink()  # Ledger creates the file itself
    return str(path)
