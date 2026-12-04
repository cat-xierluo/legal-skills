"""Register plan and run events in a ledger held by the evaluation reviewer."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_hex
from typing import Any


class RunLedgerError(Exception):
    """A plan or execution receipt could not be registered or verified."""


def canonical_hash(value: Any) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class RunLedger:
    def __init__(self, path: Path):
        self.path = path.expanduser().resolve()

    def connect(self, mode: str) -> sqlite3.Connection:
        return sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True)

    @staticmethod
    def append(db: sqlite3.Connection, kind: str, run_id: str, payload: dict) -> dict:
        event = {
            **payload,
            "kind": kind,
            "run_id": run_id,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            cursor = db.execute(
                "INSERT INTO events(kind, run_id, payload) VALUES (?, ?, ?)",
                (kind, run_id, json.dumps(event, ensure_ascii=False)),
            )
        except sqlite3.IntegrityError as exc:
            raise RunLedgerError(f"the ledger already has a {kind} event for this run") from exc
        return {**event, "sequence": cursor.lastrowid}

    @staticmethod
    def event(db: sqlite3.Connection, kind: str, run_id: str = "") -> dict:
        row = db.execute(
            "SELECT sequence, payload FROM events WHERE kind = ? AND run_id = ?",
            (kind, run_id),
        ).fetchone()
        if row is None:
            raise RunLedgerError(f"the ledger has no {kind} event for this run")
        sequence, payload = row
        event = json.loads(payload)
        if not isinstance(event, dict) or event.get("kind") != kind or event.get("run_id") != run_id:
            raise RunLedgerError(f"the ledger has an invalid {kind} event")
        return {**event, "sequence": sequence}

    def freeze(self, plan_sha: str, case_inputs: dict[str, str]) -> dict:
        # A new plan needs a new ledger so an existing run cannot be re-frozen.
        fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with closing(self.connect("rw")) as db, db:
            db.execute(
                "CREATE TABLE events(sequence INTEGER PRIMARY KEY, kind TEXT NOT NULL, "
                "run_id TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(kind, run_id))"
            )
            return self.append(db, "plan-frozen", "", {
                "nonce": token_hex(16),
                "plan_sha256": plan_sha,
                "case_inputs": case_inputs,
            })

    def start(self, run_id: str, case_id: str, candidate_sha: str, input_sha: str) -> dict:
        with closing(self.connect("rw")) as db, db:
            plan = self.event(db, "plan-frozen")
            inputs = plan.get("case_inputs")
            if not isinstance(inputs, dict) or inputs.get(case_id) != input_sha:
                raise RunLedgerError("the input does not match the frozen plan for this case")
            return self.append(db, "run-started", run_id, {
                "case_id": case_id,
                "plan_sha256": plan.get("plan_sha256"),
                "plan_receipt_sha256": canonical_hash(plan),
                "candidate_sha256": candidate_sha,
                "input_sha256": input_sha,
            })

    def finish(self, run_id: str, run: dict) -> dict:
        with closing(self.connect("rw")) as db, db:
            start = self.event(db, "run-started", run_id)
            start_sha = canonical_hash(start)
            if run.get("id") != run_id or any(
                run.get(key) != start.get(key)
                for key in ("case_id", "plan_sha256", "candidate_sha256", "input_sha256")
            ) or run.get("start_receipt_sha256") != start_sha:
                raise RunLedgerError("the run receipt does not match the registered start")
            return self.append(db, "run-finished", run_id, {
                "start_receipt_sha256": start_sha,
                "run_receipt_sha256": canonical_hash(run),
            })

    def verify(self, run: dict, plan_sha: str, pinned_plan_receipt: str) -> dict:
        run_id = run["id"]
        with closing(self.connect("ro")) as db:
            plan = self.event(db, "plan-frozen")
            start = self.event(db, "run-started", run_id)
            finish = self.event(db, "run-finished", run_id)
        if canonical_hash(plan) != pinned_plan_receipt:
            raise RunLedgerError("the frozen plan receipt differs from the reviewer's pinned receipt")
        if plan.get("plan_sha256") != plan_sha:
            raise RunLedgerError("the package plan does not match the pre-run freeze")
        if not plan["sequence"] < start["sequence"] < finish["sequence"]:
            raise RunLedgerError("expected plan freeze, run start, and run finish in that order")
        if start.get("plan_receipt_sha256") != pinned_plan_receipt or any(
            start.get(key) != run.get(key)
            for key in ("case_id", "plan_sha256", "candidate_sha256", "input_sha256")
        ):
            raise RunLedgerError("the ledger start does not match the plan and run")
        start_sha = canonical_hash(start)
        if run.get("start_receipt_sha256") != start_sha or finish.get("start_receipt_sha256") != start_sha:
            raise RunLedgerError("the run and its ledger finish do not reference the same start receipt")
        if finish.get("run_receipt_sha256") != canonical_hash(run):
            raise RunLedgerError("the run receipt differs from the record sealed at finish")
        return {
            "plan_receipt_sha256": pinned_plan_receipt,
            "plan_sequence": plan["sequence"],
            "start_sequence": start["sequence"],
            "finish_sequence": finish["sequence"],
        }
