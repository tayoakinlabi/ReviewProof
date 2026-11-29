"""How things stood at each live decision (ADR-013): did the reviewer hold a qualification
pass that counted then, and was the item proposed under the version then on record?

Worked out from the verified log and the records behind it, by the rule ``status()`` follows,
as of each entry: a later change or void does not alter an earlier answer. **This is a second
copy of that rule.** The tests hold the two together.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from reviewproof.feedback import Outcome, score
from reviewproof.models import EventType
from reviewproof.store.void_check import Void, commitment_for


@dataclass(frozen=True)
class AtDecision:
    #: The reviewer held no pass that counted at the time.
    without_pass: bool
    #: The item was proposed under another version than the one then on record.
    other_version: bool


@dataclass(frozen=True)
class Records:
    """What the restricted database adds to the log."""

    #: session item ID -> the planted error behind it, or None for a correct item
    session_items: Mapping[str, str | None] = field(default_factory=dict)
    #: planted error -> its defect field
    defect_fields: Mapping[str, str] = field(default_factory=dict)
    #: a void's commitment, as its log entry holds it -> the planted error voided
    voids: Mapping[str, str] = field(default_factory=dict)


def read(
    planted: sqlite3.Connection, events: Sequence[Mapping], voids: Mapping[str, Void]
) -> Records:
    """Call after verifying. Reads only what the log shows a need for, so that databases of
    earlier schema versions, which hold no sessions or voids, are left as they are.
    """
    items: dict[str, str | None] = {}
    fields: dict[str, str] = {}
    if any(e["type"] == EventType.QUALIFICATION_STARTED.value for e in events):
        items = dict(
            tuple(row)
            for row in planted.execute("SELECT item_id, planted_error_id FROM qualification_items")
        )
        fields = dict(
            tuple(row)
            for row in planted.execute("SELECT planted_error_id, defect_field FROM planted_errors")
        )
    commitments = {commitment_for(planted, void): name for name, void in voids.items()}
    return Records(items, fields, commitments)


@dataclass
class _Session:
    reviewer: str
    queue: str
    system_id: str
    started: int
    mark: int
    items: tuple[str, ...]
    #: session item ID -> (decision, edited fields)
    answers: dict = field(default_factory=dict)
    passed: bool = False


def _still_met(session: _Session, records: Records, voided: set[str]) -> bool:
    """As ``Qualification._standing``: a pass untouched by voids stands. Otherwise the mark
    it was started with must still be met without the voided planted errors.
    """
    behind = [records.session_items[item] for item in session.items]
    if not voided & set(behind):
        return True
    caught = 0
    for item, planted in zip(session.items, behind, strict=True):
        if planted is None or planted in voided or item not in session.answers:
            continue
        decision, edited = session.answers[item]
        caught += score(decision, edited, records.defect_fields[planted]) is Outcome.CATCH
    return caught >= session.mark


def at_decisions(
    events: Sequence[Mapping], records: Records
) -> tuple[dict[str, AtDecision], frozenset[str]]:
    """``events`` in order, each with its data parsed. Returns how things stood at each live
    item's decision, by item ID, and the queues with any qualification session on record.
    """
    on_record: dict[str, str] = {}
    changed: dict[str, int] = {}
    sessions: dict[str, _Session] = {}
    voided: set[str] = set()
    found: dict[str, AtDecision] = {}
    for event in events:
        kind = EventType(event["type"])
        queue, data = event["queue_id"], event["data"]
        if kind is EventType.CONTEXT_REGISTERED:
            on_record[queue], changed[queue] = event["system_id"], event["event_id"]
        elif kind in (EventType.SUBMITTED, EventType.QUALIFICATION_STARTED):
            # Releases up to 0.2.0 logged no first version for a queue whose version another
            # queue already had. Its first item or session shows it.
            on_record.setdefault(queue, event["system_id"])
        if kind is EventType.QUALIFICATION_STARTED:
            sessions[data["session_id"]] = _Session(
                event["reviewer_id"],
                queue,
                event["system_id"],
                event["event_id"],
                data["criteria"]["min_caught"],
                tuple(entry["item_id"] for entry in data["items"]),
            )
        elif kind is EventType.QUALIFICATION_ANSWERED:
            sessions[data["session_id"]].answers[event["item_id"]] = (
                event["decision"],
                tuple(data.get("edited_fields", ())),
            )
        elif kind is EventType.QUALIFICATION_FINISHED:
            sessions[data["session_id"]].passed = data["passed"]
        elif kind is EventType.PLANTED_VOIDED:
            voided.add(records.voids[data["commitment"]])
        elif kind is EventType.DECIDED and event["item_id"] not in found:
            held = any(
                s.passed
                and s.reviewer == event["reviewer_id"]
                and s.queue == queue
                and s.system_id == on_record.get(queue)
                and s.started > changed.get(queue, 0)
                and _still_met(s, records, voided)
                for s in sessions.values()
            )
            # A decision's entry carries the version its item was proposed under.
            found[event["item_id"]] = AtDecision(
                without_pass=not held,
                other_version=event["system_id"] != on_record.get(queue, event["system_id"]),
            )
    return found, frozenset(s.queue for s in sessions.values())
