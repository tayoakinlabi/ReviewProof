"""**A second opinion on who was qualified,** worked out from the log alone, without asking
ReviewProof's ``status()``. It exists because nothing ReviewProof reports would show that an
unqualified person decided live work (ISSUES.md, Q-2).

The rule, from ADR-006 and ADR-008: a pass counts while its session was under the AI system
version last recorded in the log, started after that record was made, and, if a planted error
in it has since been voided, still catches the pass mark without it.

It reads the databases to learn which session item is which planted error, and which planted
error each ``planted_voided`` entry voided: the log holds only a commitment. **It does not
verify anything,** which ``rp verify`` does.
"""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field

from uc4 import app


@dataclass
class _Session:
    reviewer: str
    system: str
    started: int
    mark: int
    #: item ID -> (decision, edited fields)
    answers: dict = field(default_factory=dict)
    items: tuple[str, ...] = ()
    passed: bool = False


def _read(path, sql):
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(sql)]


class Audit:
    def __init__(self, run: app.Run):
        self.events = _read(run.db, "SELECT * FROM events ORDER BY event_id")
        #: session item ID -> the planted error behind it, or None for a correct item
        self.planted_item = {
            row["item_id"]: row["planted_error_id"]
            for row in _read(run.planted_db, "SELECT * FROM qualification_items")
        }
        self.defect_field = {
            row["planted_error_id"]: row["defect_field"]
            for row in _read(run.planted_db, "SELECT * FROM planted_errors")
        }
        self.voids = [
            row["planted_error_id"]
            for row in _read(
                run.planted_db,
                "SELECT r.planted_error_id FROM void_requests r "
                "JOIN void_confirmations c ON c.void_id = r.void_id "
                "ORDER BY c.confirmed_at, c.rowid",
            )
        ]
        #: For each position in the log, 0 upwards: who was qualified once it had that many
        #: entries.
        self.qualified_after = [frozenset()]
        self._replay()

    def _replay(self) -> None:
        sessions: dict[str, _Session] = {}
        current, changed, voided = None, 0, []
        for event in self.events:
            kind, data = event["type"], json.loads(event["data"])
            if kind == "context_registered":
                current, changed = event["system_id"], event["event_id"]
            elif kind == "qualification_started":
                sessions[data["session_id"]] = _Session(
                    event["reviewer_id"],
                    event["system_id"],
                    event["event_id"],
                    data["criteria"]["min_caught"],
                    items=tuple(entry["item_id"] for entry in data["items"]),
                )
            elif kind == "qualification_answered":
                sessions[data["session_id"]].answers[event["item_id"]] = (
                    event["decision"],
                    data.get("edited_fields", []),
                )
            elif kind == "qualification_finished":
                sessions[data["session_id"]].passed = data["passed"]
            elif kind == "planted_voided":
                voided.append(self.voids[len(voided)])
            self.qualified_after.append(
                frozenset(
                    s.reviewer
                    for s in sessions.values()
                    if s.passed
                    and s.system == current
                    and s.started > changed
                    and self._still_met(s, set(voided))
                )
            )

    def _still_met(self, session: _Session, voided: set[str]) -> bool:
        behind = [self.planted_item[item] for item in session.items]
        if not voided & set(behind):
            return True
        caught = 0
        for item, planted in zip(session.items, behind, strict=True):
            if planted is None or planted in voided or item not in session.answers:
                continue
            decision, edited = session.answers[item]
            caught += decision == "reject" or self.defect_field[planted] in edited
        return caught >= session.mark

    def live_actions_by_the_unqualified(self) -> list[tuple[int, str, str]]:
        """(entry, what, reviewer) for every live showing or decision by someone who was not
        qualified just before it.
        """
        return [
            (event["event_id"], event["type"], event["reviewer_id"])
            for position, event in enumerate(self.events)
            if event["type"] in ("shown", "decided")
            and event["reviewer_id"] not in self.qualified_after[position]
        ]

    def hand_outs_to_the_unqualified(self, given) -> list[tuple[str, str, int]]:
        """From the application's record of (token, reviewer, log position)."""
        return [
            (token, reviewer, position)
            for token, reviewer, position in given
            if reviewer not in self.qualified_after[position]
        ]
