"""SQLite persistence: runs, tool calls, recommendations, decisions + hash-chained audit log.

SQLite keeps the microservice self-contained and testable; the repository layer is small
so it can be swapped for PostgreSQL (the platform standard) without touching the domain.
The audit table is append-only (UPDATE/DELETE blocked by triggers) and hash-chained.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime
from typing import Any

GENESIS = "0" * 64

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, experiment_id TEXT NOT NULL, status TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tool_calls (
  call_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, seq INTEGER NOT NULL,
  tool TEXT NOT NULL, status TEXT NOT NULL, ts TEXT NOT NULL, doc TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_tool_calls_run ON tool_calls(run_id, seq);
CREATE TABLE IF NOT EXISTS recommendations (
  recommendation_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, experiment_id TEXT NOT NULL,
  status TEXT NOT NULL, created_at TEXT NOT NULL, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (
  decision_id TEXT PRIMARY KEY, recommendation_id TEXT NOT NULL UNIQUE,
  user_id TEXT NOT NULL, decision TEXT NOT NULL, rationale TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE, ts TEXT NOT NULL,
  run_id TEXT, experiment_id TEXT, actor_type TEXT NOT NULL, actor_id TEXT NOT NULL,
  event_type TEXT NOT NULL, tool TEXT, args_hash TEXT, result_ref TEXT, outcome TEXT NOT NULL,
  reason_code TEXT, details TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_events
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_events
  BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
"""


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


class Database:
    def __init__(self, path: str = ":memory:") -> None:
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=15)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)

    # --- generic helpers ---------------------------------------------------
    def _exec(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    # --- runs --------------------------------------------------------------
    def save_run(self, run: dict[str, Any]) -> None:
        now = utcnow()
        self._exec(
            "INSERT INTO runs(run_id,experiment_id,status,created_at,updated_at,doc) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(run_id) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at, doc=excluded.doc",
            (run["run_id"], run["experiment_id"], run["status"], run.get("created_at", now), now, canonical(run)),
        )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        rows = self._exec("SELECT doc FROM runs WHERE run_id=?", (run_id,))
        return json.loads(rows[0]["doc"]) if rows else None

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._exec("SELECT doc FROM runs ORDER BY created_at DESC LIMIT ?", (limit,))
        return [json.loads(r["doc"]) for r in rows]

    # --- tool calls --------------------------------------------------------
    def save_tool_call(self, run_id: str, seq: int, rec: dict[str, Any]) -> None:
        self._exec(
            "INSERT INTO tool_calls(call_id,run_id,seq,tool,status,ts,doc) VALUES(?,?,?,?,?,?,?)",
            (rec["call_id"], run_id, seq, rec["tool"], rec["status"], rec["ts"], canonical(rec)),
        )

    def list_tool_calls(self, run_id: str) -> list[dict[str, Any]]:
        rows = self._exec("SELECT doc FROM tool_calls WHERE run_id=? ORDER BY seq", (run_id,))
        return [json.loads(r["doc"]) for r in rows]

    # --- recommendations / decisions ----------------------------------------
    def save_recommendation(self, rec: dict[str, Any]) -> None:
        self._exec(
            "INSERT INTO recommendations(recommendation_id,run_id,experiment_id,status,created_at,doc) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(recommendation_id) DO UPDATE SET status=excluded.status, doc=excluded.doc",
            (rec["recommendation_id"], rec["run_id"], rec["experiment_id"], rec["status"], rec["created_at"], canonical(rec)),
        )

    def get_recommendation(self, rid: str) -> dict[str, Any] | None:
        rows = self._exec("SELECT doc FROM recommendations WHERE recommendation_id=?", (rid,))
        return json.loads(rows[0]["doc"]) if rows else None

    def list_recommendations(self, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self._exec("SELECT doc FROM recommendations WHERE status=? ORDER BY created_at DESC", (status,))
        else:
            rows = self._exec("SELECT doc FROM recommendations ORDER BY created_at DESC")
        return [json.loads(r["doc"]) for r in rows]

    def save_decision(self, d: dict[str, Any]) -> bool:
        """UNIQUE(recommendation_id): a recommendation can be decided exactly once."""
        try:
            self._exec(
                "INSERT INTO decisions(decision_id,recommendation_id,user_id,decision,rationale,ts) VALUES(?,?,?,?,?,?)",
                (d["decision_id"], d["recommendation_id"], d["user_id"], d["decision"], d["rationale"], d["ts"]),
            )
            return True
        except sqlite3.IntegrityError:
            return False

    # --- audit ---------------------------------------------------------------
    def append_audit(
        self,
        *,
        actor_type: str,
        actor_id: str,
        event_type: str,
        outcome: str,
        run_id: str | None = None,
        experiment_id: str | None = None,
        tool: str | None = None,
        args_hash: str | None = None,
        result_ref: str | None = None,
        reason_code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")  # serialises chain heads across processes
            try:
                row = self._conn.execute("SELECT hash FROM audit_events ORDER BY seq DESC LIMIT 1").fetchone()
                prev = row["hash"] if row else GENESIS
                ev = {
                    "event_id": "evt_" + uuid.uuid4().hex[:12],
                    "ts": utcnow(),
                    "run_id": run_id,
                    "experiment_id": experiment_id,
                    "actor_type": actor_type,
                    "actor_id": actor_id,
                    "event_type": event_type,
                    "tool": tool,
                    "args_hash": args_hash,
                    "result_ref": result_ref,
                    "outcome": outcome,
                    "reason_code": reason_code,
                    "details": canonical(details or {}),
                }
                h = sha256_hex(prev + canonical(ev))
                self._conn.execute(
                    "INSERT INTO audit_events(event_id,ts,run_id,experiment_id,actor_type,actor_id,event_type,"
                    "tool,args_hash,result_ref,outcome,reason_code,details,prev_hash,hash) "
                    "VALUES(:event_id,:ts,:run_id,:experiment_id,:actor_type,:actor_id,:event_type,:tool,"
                    ":args_hash,:result_ref,:outcome,:reason_code,:details,:prev,:hash)",
                    {**ev, "prev": prev, "hash": h},
                )
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
            return {**ev, "prev_hash": prev, "hash": h}

    def list_audit(self, run_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        if run_id:
            rows = self._exec("SELECT * FROM audit_events WHERE run_id=? ORDER BY seq LIMIT ?", (run_id, limit))
        else:
            rows = self._exec("SELECT * FROM audit_events ORDER BY seq DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def verify_audit_chain(self) -> dict[str, Any]:
        prev = GENESIS
        n = 0
        for r in self._exec("SELECT * FROM audit_events ORDER BY seq"):
            d = dict(r)
            if d["prev_hash"] != prev:
                return {"valid": False, "broken_at_seq": d["seq"], "reason": "PREV_HASH_MISMATCH", "events": n}
            body = {k: d[k] for k in (
                "event_id", "ts", "run_id", "experiment_id", "actor_type", "actor_id", "event_type",
                "tool", "args_hash", "result_ref", "outcome", "reason_code", "details")}
            if sha256_hex(prev + canonical(body)) != d["hash"]:
                return {"valid": False, "broken_at_seq": d["seq"], "reason": "HASH_MISMATCH", "events": n}
            prev = d["hash"]
            n += 1
        return {"valid": True, "events": n, "head": prev}
