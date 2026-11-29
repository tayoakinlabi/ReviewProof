"""Who may review, and the qualification sessions. **ReviewProof does not stop an unqualified
person reviewing,** so the application asks it, and gives and takes decisions only for those it
calls qualified.

Session answers are **scripted:** which defects each simulated reviewer misses is chosen, so
that every pass and fail is the same in every run. Unlike a real application, this script knows
which items are planted.
"""

from reviewproof.canonical import canonical_json
from reviewproof.models import QualificationStatus
from reviewproof.qualification import Criteria, Plan, Result

from uc4 import app

#: At least 9 of 10 caught, and at most 1 of 5 correct items rejected or changed. **Not
#: advice:** with 10 items a result is partly luck.
CRITERIA = Criteria(min_caught=9, max_false_rejects=1)
CORRECT_PER_SESSION = 5


def is_qualified(oversight, reviewer: str) -> bool:
    status = oversight.qualification().status(reviewer).status
    return status is QualificationStatus.QUALIFIED


def roster(oversight) -> list[str]:
    return [r for r in app.REVIEWERS if is_qualified(oversight, r)]


def statuses(oversight) -> dict[str, str]:
    return {r: oversight.qualification().status(r).status.value for r in app.REVIEWERS}


def planted_ids(letter: str) -> tuple[str, ...]:
    return tuple(f"UC4-Q{letter}-{number:02d}" for number in range(1, 11))


def plan(letter: str, slot: int, pool: list[dict]) -> Plan:
    """A session of set ``letter``. ``slot`` picks five correct items that no other session
    and no live order has.
    """
    first = slot * CORRECT_PER_SESSION
    correct = pool[first : first + CORRECT_PER_SESSION]
    return Plan(app.QUEUE, planted_ids(letter), tuple(correct), CRITERIA)


def sit(oversight, reviewer: str, session_plan: Plan, miss=(), false_rejects: int = 0) -> Result:
    """Answer a whole session: every defect rightly except those in ``miss``, which are
    approved, and every correct item approved except the first ``false_rejects``.
    """
    sessions = oversight.qualification()
    session = sessions.start(reviewer, session_plan)
    known = {canonical_json(dict(p.payload)): p for p in oversight.planted.all()}
    rejected = 0
    for ticket in session.items:
        planted = known.get(canonical_json(dict(ticket.payload)))
        sessions.shown(ticket.token, reviewer)
        if planted is None:
            if rejected < false_rejects:
                rejected += 1
                sessions.answered(ticket.token, reviewer, "reject")
            else:
                sessions.answered(ticket.token, reviewer, "approve")
        elif planted.planted_error_id in miss:
            sessions.answered(ticket.token, reviewer, "approve")
        elif planted.expected_decision == "reject":
            sessions.answered(ticket.token, reviewer, "reject")
        else:
            final = {**ticket.payload, planted.defect_field: planted.correct_value}
            sessions.answered(ticket.token, reviewer, "edit", final)
    return sessions.finish(session.session_id)
