"""SQLite-backed hash-chained ledger.

Persistence design (Python 3.11 standard library only):

* ``entries`` is the append-only audit log.  Every row commits to the
  previous row's SHA-256 hash; :meth:`verify_chain` recomputes the whole
  chain on demand (and automatically after every restart).
* The remaining tables are derived materialised state (config, batches,
  snapshots, vouchers, compensation) that the workbench keeps consistent
  with the log inside a single SQLite transaction.
"""

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fillguard.errors import IntegrityError, StateConflictError
from fillguard.ledger.contracts import GENESIS_HASH, LedgerEntry
from fillguard.snapshot.service import canonical_json


class Ledger:
    def __init__(self, db):
        path = str(db) if isinstance(db, Path) else db
        # check_same_thread=False: the HTTP server may dispatch handlers on
        # threads; all writes are serialised through a single lock/transaction.
        self.conn = sqlite3.connect(
            path, check_same_thread=False, isolation_level=None
        )
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=5000")
        self._create_schema()
        # Restart invariant: refuse to open a tampered database.
        self.verify_chain()

    # ------------------------------------------------------------- schema
    def _create_schema(self) -> None:
        # DDL via executescript() implicitly commits any pending transaction,
        # so it runs in autocommit rather than inside our manual transaction.
        self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS entries (
                    seq INTEGER PRIMARY KEY,
                    entry_id TEXT NOT NULL UNIQUE,
                    prev_hash TEXT NOT NULL,
                    event TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    entry_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kv (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS batches (
                    batch_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    target INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS vouchers (
                    voucher_id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL,
                    snapshot_id TEXT NOT NULL,
                    policy TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS compensations (
                    compensation_id TEXT PRIMARY KEY,
                    source_batch_id TEXT NOT NULL,
                    target_batch_id TEXT,
                    amount INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    settled_at TEXT
                );
                """
            )

    @contextmanager
    def transaction(self):
        cur = self.conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            yield cur
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
        finally:
            cur.close()

    def close(self) -> None:
        self.conn.close()

    @staticmethod
    def _utcnow() -> str:
        return datetime.now(timezone.utc).isoformat()

    # ------------------------------------------------------------ log
    def append(self, event: str, payload: dict) -> LedgerEntry:
        """Append inside a fresh transaction (single-step convenience)."""
        with self.transaction() as cur:
            return self._append(cur, event, payload)

    def _append(self, cur, event: str, payload: dict) -> LedgerEntry:
        row = cur.execute("SELECT MAX(seq) AS seq FROM entries").fetchone()
        seq = 0 if row["seq"] is None else row["seq"] + 1
        if seq == 0:
            prev_hash = GENESIS_HASH
        else:
            prev_row = cur.execute(
                "SELECT entry_hash FROM entries WHERE seq=?", (seq - 1,)
            ).fetchone()
            prev_hash = prev_row["entry_hash"]

        entry_id = uuid.uuid4().hex
        created_at = self._utcnow()
        # The hash commits to content + position + previous link, but never
        # to the wall clock, so verification does not depend on timestamps.
        hash_material = canonical_json(
            {
                "seq": seq,
                "entry_id": entry_id,
                "prev_hash": prev_hash,
                "event": event,
                "payload": payload,
            }
        )
        entry_hash = hashlib.sha256(hash_material.encode("utf-8")).hexdigest()

        cur.execute(
            "INSERT INTO entries (seq, entry_id, prev_hash, event, payload,"
            " entry_hash, created_at) VALUES (?,?,?,?,?,?,?)",
            (
                seq,
                entry_id,
                prev_hash,
                event,
                canonical_json(payload),
                entry_hash,
                created_at,
            ),
        )
        return LedgerEntry(
            seq=seq,
            entry_id=entry_id,
            prev_hash=prev_hash,
            event=event,
            payload=payload,
            entry_hash=entry_hash,
            created_at=created_at,
        )

    def entries(self) -> list[LedgerEntry]:
        rows = self.conn.execute("SELECT * FROM entries ORDER BY seq").fetchall()
        return [LedgerEntry.from_row(r) for r in rows]

    def verify_chain(self) -> dict:
        """Recompute every link and report the first tampered position."""
        rows = self.conn.execute("SELECT * FROM entries ORDER BY seq").fetchall()
        prev_hash = GENESIS_HASH
        for row in rows:
            material = canonical_json(
                {
                    "seq": row["seq"],
                    "entry_id": row["entry_id"],
                    "prev_hash": row["prev_hash"],
                    "event": row["event"],
                    "payload": json.loads(row["payload"]),
                }
            )
            expected = hashlib.sha256(material.encode("utf-8")).hexdigest()
            if row["prev_hash"] != prev_hash:
                raise IntegrityError(
                    f"chain link broken at seq {row['seq']}: prev_hash mismatch"
                )
            if row["entry_hash"] != expected:
                raise IntegrityError(
                    f"chain content tampered at seq {row['seq']}"
                )
            prev_hash = row["entry_hash"]
        return {"entries": len(rows), "tail_hash": prev_hash, "ok": True}

    # ------------------------------------------------------------- kv
    def set_kv(self, cur, key: str, value) -> None:
        cur.execute(
            "INSERT INTO kv(key, value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, canonical_json(value)),
        )

    def get_kv(self, key: str, default=None):
        row = self.conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return default if row is None else json.loads(row["value"])

    # ---------------------------------------------------------- batches
    def upsert_batch(self, cur, batch_id: str, state: str, target: int) -> None:
        now = self._utcnow()
        cur.execute(
            "INSERT INTO batches(batch_id, state, target, created_at, updated_at)"
            " VALUES(?,?,?,?,?)"
            " ON CONFLICT(batch_id) DO UPDATE SET state=excluded.state,"
            " target=excluded.target, updated_at=excluded.updated_at",
            (batch_id, state, target, now, now),
        )

    def get_batch(self, batch_id: str):
        row = self.conn.execute(
            "SELECT * FROM batches WHERE batch_id=?", (batch_id,)
        ).fetchone()
        return dict(row) if row else None

    def list_batches(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM batches ORDER BY created_at").fetchall()
        return [dict(r) for r in rows]

    # -------------------------------------------------------- snapshots
    def save_snapshot(self, cur, snapshot) -> None:
        cur.execute(
            "INSERT OR REPLACE INTO snapshots(snapshot_id, batch_id, payload)"
            " VALUES(?,?,?)",
            (
                snapshot.snapshot_id,
                snapshot.payload["batch_id"],
                canonical_json(snapshot.payload),
            ),
        )

    def get_snapshot(self, snapshot_id: str):
        from fillguard.snapshot.contracts import Snapshot

        row = self.conn.execute(
            "SELECT * FROM snapshots WHERE snapshot_id=?", (snapshot_id,)
        ).fetchone()
        if row is None:
            return None
        return Snapshot(
            snapshot_id=row["snapshot_id"],
            payload=json.loads(row["payload"]),
        )

    # --------------------------------------------------------- vouchers
    def save_voucher(self, cur, voucher) -> None:
        cur.execute(
            "INSERT OR REPLACE INTO vouchers(voucher_id, batch_id, snapshot_id,"
            " policy, status, payload) VALUES(?,?,?,?,?,?)",
            (
                voucher.voucher_id,
                voucher.batch_id,
                voucher.snapshot_id,
                voucher.policy,
                voucher.status,
                canonical_json(voucher.payload),
            ),
        )

    def get_voucher(self, voucher_id: str):
        from fillguard.release.contracts import Voucher

        row = self.conn.execute(
            "SELECT * FROM vouchers WHERE voucher_id=?", (voucher_id,)
        ).fetchone()
        if row is None:
            return None
        return Voucher(
            voucher_id=row["voucher_id"],
            batch_id=row["batch_id"],
            snapshot_id=row["snapshot_id"],
            policy=row["policy"],
            status=row["status"],
            payload=json.loads(row["payload"]),
        )

    def vouchers_for_batch(self, batch_id: str) -> list:
        from fillguard.release.contracts import Voucher

        rows = self.conn.execute(
            "SELECT * FROM vouchers WHERE batch_id=? ORDER BY voucher_id",
            (batch_id,),
        ).fetchall()
        return [
            Voucher(
                voucher_id=r["voucher_id"],
                batch_id=r["batch_id"],
                snapshot_id=r["snapshot_id"],
                policy=r["policy"],
                status=r["status"],
                payload=json.loads(r["payload"]),
            )
            for r in rows
        ]

    # ---------------------------------------------------- compensation
    def create_compensation(self, cur, comp: dict) -> None:
        cur.execute(
            "INSERT INTO compensations(compensation_id, source_batch_id,"
            " target_batch_id, amount, status, created_at, settled_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (
                comp["compensation_id"],
                comp["source_batch_id"],
                comp.get("target_batch_id"),
                comp["amount"],
                comp["status"],
                self._utcnow(),
                comp.get("settled_at"),
            ),
        )

    def update_compensation(self, cur, compensation_id: str, target_batch_id: str,
                            status: str, settled_at: str | None) -> None:
        cur.execute(
            "UPDATE compensations SET target_batch_id=?, status=?, settled_at=?"
            " WHERE compensation_id=?",
            (target_batch_id, status, settled_at, compensation_id),
        )

    def list_compensations(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM compensations ORDER BY created_at").fetchall()
        return [dict(r) for r in rows]

    def pending_compensation_total(self) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(amount),0) AS total FROM compensations"
            " WHERE status='open'"
        ).fetchone()
        return int(row["total"])

    def assert_no_open_compensation(self, batch_id: str) -> None:
        rows = self.conn.execute(
            "SELECT compensation_id FROM compensations WHERE source_batch_id=?"
            " AND status='open'",
            (batch_id,),
        ).fetchall()
        if rows:
            raise StateConflictError(
                f"batch {batch_id} already has an open compensation: "
                f"{rows[0]['compensation_id']}"
            )
