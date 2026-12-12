"""demo / bench / fuzz entry points.

* :func:`demo` replays the exact incident described in the project brief
  and ends with the four-check acceptance suite;
* :func:`bench` drives the full pipeline over the deterministic
  :data:`fillguard.matrix.CASES` matrix and reports p95 latency and peak
  memory;
* :func:`fuzz` runs seeded random batches through the same services and
  asserts every partition invariant on every trial.
"""

import hashlib
import random
import resource
import time

from fillguard.coverage.service import acceptance_suite, temp_db
from fillguard.intake.service import IntakeService
from fillguard.matrix import cases as matrix_cases
from fillguard.matrix import drift_for
from fillguard.net.service import NetService
from fillguard.release.contracts import Policy, VoucherStatus
from fillguard.snapshot.service import SnapshotService
from fillguard.tare.contracts import Tare, ZeroDrift
from fillguard.workbench import Workbench

# --- The incident from the brief ------------------------------------------
INCIDENT = {
    "gross": [1000, 1002, 999],
    "tare": 100,
    "zero_drift": -5,
    "naive_net": [900, 902, 899],
    "corrected_net": [905, 907, 904],
    "target": 905,
}


def demo(db=None) -> dict:
    """Full settled-lock walkthrough with a compensated next batch."""
    db_path = db or temp_db()
    wb = Workbench(db_path)
    incident = dict(INCIDENT)

    config = wb.configure(
        {
            "tare": incident["tare"],
            "zero_drift": incident["zero_drift"],
            "target": incident["target"],
        }
    )["config"]

    # Batch B-001: evaluated with the drift uncorrected at release time.
    up1 = wb.upload({"batch_id": "B-001", "gross": incident["gross"]})
    net1 = up1["net"]
    assert net1["samples"][0]["naive_net"] in (900,)
    assert [s["naive_net"] for s in net1["samples"]] == incident["naive_net"]
    assert [s["corrected_net"] for s in net1["samples"]] == incident["corrected_net"]

    rel1 = wb.release({"batch_id": "B-001", "published_view": "naive"})
    voucher1 = rel1["voucher"]
    comp = rel1["compensation"]
    assert voucher1["policy"] == Policy.SETTLED_LOCK.value
    assert voucher1["status"] == VoucherStatus.SETTLED_LOCK.value
    assert voucher1["payload"]["declared_net"] == incident["naive_net"]
    assert voucher1["payload"]["corrected_net"] == incident["corrected_net"]
    assert comp["amount"] == 15  # 3 samples x 5 units of understatement

    # The reopen-zero emergency path must be refused without explicit opt-in.
    reopen_blocked = False
    try:
        wb.release({"batch_id": "B-001", "policy": "reopen-zero"})
    except Exception:
        reopen_blocked = True
    assert reopen_blocked

    # Batch B-002: the next batch absorbs the compensation.  Its fill target
    # is reduced by the carried bias so cumulative declared weight converges.
    adjusted_target = incident["target"] - comp["amount"] // len(incident["gross"])
    gross2 = [g - 5 for g in incident["gross"]]  # 995/997/994
    up2 = wb.upload(
        {"batch_id": "B-002", "gross": gross2, "target": adjusted_target}
    )
    rel2 = wb.release({"batch_id": "B-002", "published_view": "naive"})
    settled = wb.settle_compensation({"batch_id": "B-002"})
    assert settled["total_amount"] == 15

    tare = Tare(config["tare"])
    drift = ZeroDrift(config["zero_drift"])
    from fillguard.net.contracts import NetBatch

    net_batches = [
        NetBatch.from_dict(up1["net"]),
        NetBatch.from_dict(up2["net"]),
    ]
    acceptance = acceptance_suite(
        net_batches=net_batches,
        tare=tare,
        drift=drift,
        workbench=wb,
        db_path=db_path,
    )
    # The restart check closes the original workbench and opens a fresh one
    # against the same file; keep using that reopened instance afterwards.
    wb = Workbench(db_path)
    result = {
        "decision": Policy.SETTLED_LOCK.value,
        "incident": incident,
        "config": config,
        "batch_b001": {
            "naive_net": incident["naive_net"],
            "corrected_net": incident["corrected_net"],
            "voucher_id": voucher1["voucher_id"],
            "snapshot_id": voucher1["snapshot_id"],
            "status": voucher1["status"],
        },
        "compensation": {
            "compensation_id": comp["compensation_id"],
            "amount": comp["amount"],
            "settled_on_batch": "B-002",
            "adjusted_target": adjusted_target,
        },
        "reopen_zero_blocked_without_opt_in": True,
        "acceptance": acceptance,
        "audit_tail": wb.audit()["entries"][-1]["event"],
    }
    wb.close()
    return result


def bench() -> dict:
    """Run the whole matrix through intake -> net -> snapshot -> fingerprint."""
    cases = matrix_cases()
    latencies = []
    start_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    for _, gross, tare_value in cases:
        tare = Tare(tare_value)
        drift = ZeroDrift(drift_for(_))
        net_service = NetService(tare, drift)
        t0 = time.perf_counter()
        intake = IntakeService.intake(f"B-{_}", [gross])
        net_batch = net_service.evaluate(intake, target=gross - tare_value)
        snapshot = SnapshotService.capture(net_batch)
        SnapshotService.verify(snapshot)
        latencies.append(time.perf_counter() - t0)
    peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    ordered = sorted(latencies)
    p95_index = int(len(ordered) * 0.95)
    return {
        "rows": len(cases),
        "p95_seconds": ordered[p95_index],
        "max_seconds": ordered[-1],
        "peak_rss_kib": peak_rss,
        "delta_rss_kib": peak_rss - start_rss,
        "peak_bytes": peak_rss * 1024,
    }


def fuzz(trials: int = 200, seed: int = 20261212) -> dict:
    """Seeded random batches; every trial must satisfy conservation."""
    rng = random.Random(seed)
    digest = hashlib.sha256()
    for trial in range(trials):
        n = rng.randint(1, 24)
        tare_value = rng.randint(0, 120)
        drift_value = rng.randint(-20, 20)
        gross = [rng.randint(tare_value + 50, tare_value + 1050) for _ in range(n)]
        target = rng.randint(50, 1000)

        tare = Tare(tare_value)
        drift = ZeroDrift(drift_value)
        net_service = NetService(tare, drift)
        intake = IntakeService.intake(f"F-{trial}", gross)
        net_batch = net_service.evaluate(intake, target)
        snapshot = SnapshotService.capture(net_batch)
        SnapshotService.verify(snapshot)
        digest.update(snapshot.snapshot_id.encode())

        # Independent re-derivation of the invariant, not using the service.
        for sample in net_batch.samples:
            assert sample.gross == tare_value + drift_value + sample.corrected_net
            assert sample.corrected_net - sample.naive_net == -drift_value

    # And a persistence/restart fuzz round through the real workbench.
    wb = Workbench(temp_db())
    wb.configure({"tare": 100, "zero_drift": -5, "target": 905})
    for trial in range(20):
        gross = [rng.randint(950, 1050) for _ in range(rng.randint(1, 8))]
        wb.upload({"batch_id": f"RF-{trial}", "gross": gross})
        wb.release({"batch_id": f"RF-{trial}"})
    status = wb.status()
    chain = wb.ledger.verify_chain()
    wb.close()

    return {
        "trials": trials,
        "persistence_rounds": 20,
        "batches_on_disk": len(status["batches"]),
        "chain_entries": chain["entries"],
        "digest": digest.hexdigest(),
        "seed": seed,
    }
