"""Persistance SQLite : missions, exécutions, tentatives, résultats de tests, erreurs."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS missions (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    plan_json TEXT NOT NULL,
    plan_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    site_version TEXT NOT NULL,
    approved INTEGER NOT NULL,
    max_attempts INTEGER NOT NULL,
    status TEXT NOT NULL,              -- running | success | failed | blocked | unverified | error
    summary TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    n INTEGER NOT NULL,
    plan_json TEXT NOT NULL,
    workdir TEXT NOT NULL,
    executed INTEGER NOT NULL,          -- 1 seulement si pytest a réellement produit un rapport
    exit_code INTEGER,
    passed INTEGER NOT NULL,
    failed INTEGER NOT NULL,
    duration REAL NOT NULL,
    steps_json TEXT,
    repair_json TEXT,                   -- corrections appliquées AVANT cette tentative
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS test_results (
    id INTEGER PRIMARY KEY,
    attempt_id INTEGER NOT NULL REFERENCES attempts(id),
    name TEXT NOT NULL,
    outcome TEXT NOT NULL,
    message TEXT
);
CREATE TABLE IF NOT EXISTS errors (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    attempt_id INTEGER REFERENCES attempts(id),
    kind TEXT NOT NULL,
    test_name TEXT,
    message TEXT NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0
);
"""


def home() -> Path:
    p = Path(os.environ.get("PHANTOM_HOME") or Path(__file__).resolve().parent.parent / "var")
    p.mkdir(parents=True, exist_ok=True)
    return p


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    conn = sqlite3.connect(home() / "phantom.db")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def create_mission(text: str, plan: dict) -> int:
    with connect() as c:
        return c.execute("INSERT INTO missions (text, plan_json, created_at) VALUES (?, ?, ?)",
                         (text, json.dumps(plan, ensure_ascii=False), now())).lastrowid


def get_mission(mission_id: int) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM missions WHERE id = ?", (mission_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["plan"] = json.loads(d["plan_json"])
    return d


def update_mission_plan(mission_id: int, plan: dict):
    with connect() as c:
        c.execute("UPDATE missions SET plan_json = ?, plan_version = plan_version + 1 WHERE id = ?",
                  (json.dumps(plan, ensure_ascii=False), mission_id))


def list_missions() -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute("""
            SELECT m.id, m.text, m.plan_version, m.created_at,
                   (SELECT status FROM runs WHERE mission_id = m.id ORDER BY id DESC LIMIT 1) AS last_status,
                   (SELECT COUNT(*) FROM runs WHERE mission_id = m.id) AS runs
            FROM missions m ORDER BY m.id DESC""")]


def create_run(mission_id: int, site_version: str, approved: bool, max_attempts: int) -> int:
    with connect() as c:
        return c.execute("""INSERT INTO runs (mission_id, site_version, approved, max_attempts, status, started_at)
                            VALUES (?, ?, ?, ?, 'running', ?)""",
                         (mission_id, site_version, int(approved), max_attempts, now())).lastrowid


def finish_run(run_id: int, status: str, summary: str):
    with connect() as c:
        c.execute("UPDATE runs SET status = ?, summary = ?, finished_at = ? WHERE id = ?",
                  (status, summary, now(), run_id))


def add_attempt(run_id: int, n: int, plan: dict, workdir: str, result, steps_log, repair, note: str) -> int:
    with connect() as c:
        aid = c.execute("""INSERT INTO attempts (run_id, n, plan_json, workdir, executed, exit_code, passed, failed,
                                                 duration, steps_json, repair_json, note, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (run_id, n, json.dumps(plan, ensure_ascii=False), workdir, int(result.executed),
                         result.exit_code, result.passed, result.failed, round(result.duration, 2),
                         json.dumps(steps_log, ensure_ascii=False) if steps_log else None,
                         json.dumps(repair, ensure_ascii=False) if repair else None, note, now())).lastrowid
        for t in result.tests:
            c.execute("INSERT INTO test_results (attempt_id, name, outcome, message) VALUES (?, ?, ?, ?)",
                      (aid, t.name, t.outcome, t.message))
        return aid


def add_error(run_id: int, attempt_id: int | None, kind: str, message: str, test_name: str | None = None):
    with connect() as c:
        c.execute("INSERT INTO errors (run_id, attempt_id, kind, test_name, message) VALUES (?, ?, ?, ?, ?)",
                  (run_id, attempt_id, kind, test_name, message))


def resolve_errors(run_id: int, passed_tests: set[str]):
    """Marque résolues les erreurs dont le test passe lors de la dernière tentative."""
    with connect() as c:
        for name in passed_tests:
            c.execute("UPDATE errors SET resolved = 1 WHERE run_id = ? AND test_name = ?", (run_id, name))


def get_run(run_id: int) -> dict | None:
    with connect() as c:
        run = c.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not run:
            return None
        run = dict(run)
        run["attempts"] = []
        for a in c.execute("SELECT * FROM attempts WHERE run_id = ? ORDER BY n", (run_id,)):
            a = dict(a)
            a["tests"] = [dict(t) for t in c.execute(
                "SELECT name, outcome, message FROM test_results WHERE attempt_id = ? ORDER BY id", (a["id"],))]
            a["steps"] = json.loads(a["steps_json"]) if a["steps_json"] else None
            a["repair"] = json.loads(a["repair_json"]) if a["repair_json"] else None
            run["attempts"].append(a)
        run["errors"] = [dict(e) for e in c.execute("SELECT * FROM errors WHERE run_id = ? ORDER BY id", (run_id,))]
    return run


def list_runs(limit: int = 30, mission_id: int | None = None) -> list[dict]:
    q = "SELECT r.*, (SELECT COUNT(*) FROM attempts WHERE run_id = r.id) AS n_attempts FROM runs r"
    args: tuple = ()
    if mission_id is not None:
        q += " WHERE r.mission_id = ?"
        args = (mission_id,)
    with connect() as c:
        return [dict(r) for r in c.execute(q + " ORDER BY r.id DESC LIMIT ?", args + (limit,))]


def stats() -> dict:
    """Taux de réussite global et erreurs non résolues de la dernière exécution de chaque mission."""
    with connect() as c:
        rows = c.execute("SELECT status, COUNT(*) n FROM runs WHERE status != 'running' GROUP BY status").fetchall()
        by_status = {r["status"]: r["n"] for r in rows}
        unfinished = c.execute("SELECT COUNT(*) FROM runs WHERE status = 'running'").fetchone()[0]
        unresolved = [dict(r) for r in c.execute("""
            SELECT e.*, r.mission_id, r.site_version FROM errors e JOIN runs r ON r.id = e.run_id
            WHERE e.resolved = 0
              AND r.id IN (SELECT MAX(id) FROM runs WHERE status != 'running' GROUP BY mission_id)
              AND (e.attempt_id IS NULL OR e.attempt_id = (SELECT MAX(id) FROM attempts WHERE run_id = r.id))
            ORDER BY e.id DESC""")]
    total = sum(by_status.values())
    return {
        "total_runs": total,
        "unfinished": unfinished,  # en cours, ou interrompues brutalement : hors du taux de réussite
        "by_status": by_status,
        "success_rate": (by_status.get("success", 0) / total) if total else None,
        "unresolved": unresolved,
    }
