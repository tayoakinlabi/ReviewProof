"""The review application's own storage: tickets, who each is for, reviewers' edits and the
list of paused runs. **Reviewers must have no access to this file:** it holds tickets of
planted items beside real ones, and the content of both.

Two names are kept, apart from each other. ``named``, kept for each paused action, is the
reviewer given to ReviewProof at submission, which must never change (ISSUES.md, Q-4).
``holder``, kept for each ticket, is who has it now. **No key is kept with a ticket,** so
the tickets do not say which arrived together (ISSUES.md, Q-6).
"""

import json
import sqlite3
from collections.abc import Callable, Sequence
from contextlib import closing
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS assignments (
    key TEXT PRIMARY KEY, named TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tickets (
    token TEXT PRIMARY KEY, payload TEXT NOT NULL, holder TEXT NOT NULL, day INTEGER NOT NULL,
    decided_by TEXT, decided_day INTEGER);
CREATE TABLE IF NOT EXISTS given (
    token TEXT NOT NULL, reviewer TEXT NOT NULL, log_position INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS handovers (
    token TEXT NOT NULL, old TEXT NOT NULL, new TEXT NOT NULL, day INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS held (day INTEGER NOT NULL, tickets INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS edits (
    edit_id INTEGER PRIMARY KEY, key TEXT NOT NULL, shown TEXT NOT NULL, final TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, day INTEGER NOT NULL, state TEXT NOT NULL,
    resumed INTEGER NOT NULL DEFAULT 0, problem TEXT);
CREATE TABLE IF NOT EXISTS steps (label TEXT NOT NULL, pid INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS statuses (
    step TEXT NOT NULL, reviewer TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    step TEXT NOT NULL, reviewer TEXT NOT NULL, session_set TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS voids (step TEXT NOT NULL, planted_error_id TEXT NOT NULL);
"""


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


class NobodyQualified(RuntimeError):
    """A ticket would have no qualified reviewer, so nothing may be submitted."""


class Desk:
    def __init__(
        self,
        path: Path,
        *,
        roster: Sequence[str] = (),
        day: int = 0,
        position: Callable[[], int] = lambda: 0,
    ):
        """``roster``: who may be given new tickets now. ``position``: how many entries the
        log holds, noted whenever a ticket is given to someone.
        """
        self.path = Path(path)
        self.roster = tuple(roster)
        self.day = day
        self._position = position
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(_SCHEMA)

    def query(self, sql: str, arguments=()) -> list[tuple]:
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(sql, arguments).fetchall()

    # ------------------------------------------------------------- what ReviewedTool calls

    def reviewer_for(self, key: str) -> str:
        """The reviewer **named at submission**, the same every time it is asked. A new action
        goes to the next qualified reviewer in turn.
        """
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT named FROM assignments WHERE key = ?", (key,)).fetchone()
            if row is None:
                if not self.roster:
                    raise NobodyQualified("nobody is qualified to be given this ticket")
                count = db.execute("SELECT COUNT(*) FROM assignments").fetchone()[0]
                row = (self.roster[count % len(self.roster)],)
                db.execute("INSERT INTO assignments VALUES (?, ?)", (key, row[0]))
        return row[0]

    def enqueue_for(self, ticket, reviewer: str) -> None:
        """Called for every ticket on every submit, with the name given at submission. A
        known token is ignored: storing the name again would take back a passed-on ticket.
        """
        if self.query("SELECT 1 FROM tickets WHERE token = ?", (ticket.token,)):
            return
        self.query(
            "INSERT INTO tickets (token, payload, holder, day) VALUES (?, ?, ?, ?)",
            (ticket.token, _canonical(dict(ticket.payload)), reviewer, self.day),
        )
        self._give(ticket.token, reviewer)

    def edit_for(self, key: str, proposal: dict) -> dict:
        """The reviewer's version of the agent's proposal. A real and a planted ticket share
        ``key``, and this application does not know which is which. The real one is the ticket
        whose content is the proposal (ADR-011).
        """
        rows = self.query(
            "SELECT final FROM edits WHERE key = ? AND shown = ? ORDER BY edit_id",
            (key, _canonical(proposal)),
        )
        if not rows:
            raise LookupError("no edit is kept for this proposal")
        return json.loads(rows[0][0])

    # ------------------------------------------------------------- the review queue

    def _give(self, token: str, reviewer: str) -> None:
        self.query("INSERT INTO given VALUES (?, ?, ?)", (token, reviewer, self._position()))

    def hand_over(self, roster: Sequence[str]) -> int:
        """Move waiting tickets away from anyone not in ``roster``, one at a time and by
        the same rule for each. ``named`` never changes. Returns how many tickets are left
        waiting because nobody may have them.
        """
        waiting = self.query(
            "SELECT token, holder FROM tickets WHERE decided_by IS NULL ORDER BY rowid"
        )
        held = moved = 0
        for token, holder in waiting:
            if holder in roster:
                continue
            if not roster:
                held += 1
                continue
            new = roster[moved % len(roster)]
            moved += 1
            self.query("UPDATE tickets SET holder = ? WHERE token = ?", (new, token))
            self.query("INSERT INTO handovers VALUES (?, ?, ?, ?)", (token, holder, new, self.day))
            self._give(token, new)
        self.query("INSERT INTO held VALUES (?, ?)", (self.day, held))
        return held

    def waiting_tickets(self, reviewer: str) -> list[tuple[str, dict]]:
        rows = self.query(
            "SELECT token, payload FROM tickets "
            "WHERE holder = ? AND decided_by IS NULL ORDER BY rowid",
            (reviewer,),
        )
        return [(token, json.loads(payload)) for token, payload in rows]

    def keep_edit(self, key: str, shown: dict, final: dict) -> None:
        self.query(
            "INSERT INTO edits (key, shown, final) VALUES (?, ?, ?)",
            (key, _canonical(shown), _canonical(final)),
        )

    def mark_decided(self, token: str, reviewer: str) -> None:
        self.query(
            "UPDATE tickets SET decided_by = ?, decided_day = ? WHERE token = ?",
            (reviewer, self.day, token),
        )

    # ------------------------------------------------------------- paused runs

    def add_run(self, run_id: str) -> None:
        self.query(
            "INSERT INTO runs (run_id, day, state) VALUES (?, ?, 'paused')", (run_id, self.day)
        )

    def paused_runs(self) -> list[str]:
        rows = self.query("SELECT run_id FROM runs WHERE state = 'paused' ORDER BY rowid")
        return [run_id for (run_id,) in rows]

    def end_run(self, run_id: str, state: str, problem: str | None = None) -> None:
        self.query(
            "UPDATE runs SET state = ?, resumed = resumed + 1, problem = ? WHERE run_id = ?",
            (state, problem, run_id),
        )
