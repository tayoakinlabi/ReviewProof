"""The review application's own storage: its queue of tickets, its list of paused runs, and
reviewers' edits. Reviewers must have no access to this file: it holds tickets of planted items
beside real ones, and the content of both.

Each method opens its own connection, because an agent library may call from another thread.
"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

REVIEWERS = ("r-201", "r-202")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS assignments (key TEXT PRIMARY KEY, reviewer TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tickets (
    token TEXT PRIMARY KEY, payload TEXT NOT NULL, reviewer TEXT NOT NULL,
    decided INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS edits (
    edit_id INTEGER PRIMARY KEY, key TEXT NOT NULL, shown TEXT NOT NULL, final TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    thread TEXT PRIMARY KEY, state TEXT NOT NULL, resumed INTEGER NOT NULL DEFAULT 0,
    problem TEXT);
CREATE TABLE IF NOT EXISTS stages (name TEXT NOT NULL, day INTEGER NOT NULL, pid INTEGER);
"""


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


class Desk:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._execute_script()

    def _execute_script(self) -> None:
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(_SCHEMA)

    def query(self, sql: str, arguments=()) -> list[tuple]:
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, arguments).fetchall()

    # ------------------------------------------------------------- what ReviewedTool calls

    def reviewer_for(self, key: str) -> str:
        """The reviewer of one paused action, fixed the first time it is asked for. Reviewers
        take turns.
        """
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT reviewer FROM assignments WHERE key = ?", (key,)).fetchone()
            if row is None:
                count = db.execute("SELECT COUNT(*) FROM assignments").fetchone()[0]
                row = (REVIEWERS[count % len(REVIEWERS)],)
                db.execute("INSERT INTO assignments VALUES (?, ?)", (key, row[0]))
        return row[0]

    def enqueue_for(self, ticket, reviewer: str) -> None:
        """Called for every ticket on every submit, so a known token is ignored."""
        self.query(
            "INSERT OR IGNORE INTO tickets (token, payload, reviewer) VALUES (?, ?, ?)",
            (ticket.token, _canonical(dict(ticket.payload)), reviewer),
        )

    def edit_for(self, key: str, proposal: dict) -> dict:
        """The reviewer's version of the agent's proposal (DESIGN.md, section 6). A real and
        a planted ticket share ``key``, and this application does not know which is which. The
        real one is the ticket whose content is the proposal.
        """
        wanted = _canonical(proposal)
        rows = self.query(
            "SELECT final FROM edits WHERE key = ? AND shown = ? ORDER BY edit_id", (key, wanted)
        )
        if not rows:
            raise LookupError("no edit is kept for this proposal")
        return json.loads(rows[0][0])

    # ------------------------------------------------------------- the review queue

    def waiting_tickets(self, reviewer: str) -> list[tuple[str, dict]]:
        rows = self.query(
            "SELECT token, payload FROM tickets WHERE reviewer = ? AND decided = 0 ORDER BY rowid",
            (reviewer,),
        )
        return [(token, json.loads(payload)) for token, payload in rows]

    def keep_edit(self, key: str, shown: dict, final: dict) -> None:
        self.query(
            "INSERT INTO edits (key, shown, final) VALUES (?, ?, ?)",
            (key, _canonical(shown), _canonical(final)),
        )

    def mark_decided(self, token: str) -> None:
        self.query("UPDATE tickets SET decided = 1 WHERE token = ?", (token,))

    # ------------------------------------------------------------- paused runs

    def add_run(self, thread: str) -> None:
        self.query("INSERT INTO runs (thread, state) VALUES (?, 'paused')", (thread,))

    def paused_runs(self) -> list[str]:
        rows = self.query("SELECT thread FROM runs WHERE state = 'paused' ORDER BY rowid")
        return [thread for (thread,) in rows]

    def end_run(self, thread: str, state: str, problem: str | None = None) -> None:
        self.query(
            "UPDATE runs SET state = ?, resumed = resumed + 1, problem = ? WHERE thread = ?",
            (state, problem, thread),
        )

    def record_stage(self, name: str, day: int, pid: int) -> None:
        self.query("INSERT INTO stages VALUES (?, ?, ?)", (name, day, pid))
