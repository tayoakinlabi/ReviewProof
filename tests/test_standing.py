"""The report's "Who decided, and on what" (ADR-013, REQ-067).

The report works the answer out from the log by its own copy of the rule ``status()`` follows,
so at every decision here ``status()`` is asked first, and the two must agree.
"""

from datetime import datetime, timezone

import pytest
from deploy import QUEUE, item
from qual_support import is_correct, load_pool, plan
from test_report import Text, rows

from reviewproof.metrics import load
from reviewproof.metrics.eligibility import AtDecision, Records, at_decisions
from reviewproof.models import QualificationStatus
from reviewproof.report import build, html
from reviewproof.simulator import SimulatedClock

NO_PASS = "Live decisions by a reviewer with no pass that counted at the time: "
OTHER = "Live decisions on items proposed under another version than the one then on record: "
NOT_CHECKED = "not checked: no qualification session is on record for this queue"
ADVICE = "check how your application enforces it"


class Weeks:
    """A queue with live planted errors, whose every decision is noted with what ``status()``
    said just before it.
    """

    def __init__(self, deployment):
        self.d = deployment
        self.clock = SimulatedClock(datetime(2026, 3, 2, 9, tzinfo=timezone.utc))
        self.ov = deployment.open(clock=self.clock)
        deployment.load_planted(self.ov)
        self.number = 0
        #: item ID -> (what status() said: no pass, another version than on record)
        self.expected = {}

    def submit(self):
        self.number += 1
        self.clock.advance(60)
        return self.ov.submit(item(self.number % 20, deviation_id=f"DEV-2027-{self.number:04d}"))

    def decide(self, tickets, reviewer, old_version=False):
        for ticket in tickets:
            self.clock.advance(60)
            self.ov.shown(ticket.token, reviewer)
            held = self.ov.qualification().status(reviewer).status
            [last] = self.d.query("SELECT MAX(event_id) AS n FROM events")
            self.ov.decided(ticket.token, reviewer, "reject")
            [row] = self.d.query(
                "SELECT item_id FROM events WHERE type = 'decided' AND event_id > ?", (last["n"],)
            )
            self.expected[row["item_id"]] = (
                held is not QualificationStatus.QUALIFIED,
                old_version,
            )

    def qualify(self, reviewer, ids, miss=0):
        """One passed session. With ``miss`` 2 it passes with exactly the mark. Returns the
        defects that were caught.
        """
        self.clock.advance(60)
        sessions = self.ov.qualification()
        session = sessions.start(reviewer, plan(ids))
        defects = [i for i in session.items if not is_correct(i.payload)]
        missed = {i.token for i in defects[:miss]}
        for one in session.items:
            reject = not is_correct(one.payload) and one.token not in missed
            sessions.answered(one.token, reviewer, "reject" if reject else "approve")
        result = sessions.finish(session.session_id)
        assert result.passed and result.caught == len(ids) - miss
        return defects[miss:]

    def void_one_of(self, caught):
        """Void the planted error behind one of these session items."""
        [row] = self.d.query(
            "SELECT planted_error_id AS p FROM qualification_items WHERE payload LIKE ?",
            (f"%{caught[0].payload['deviation_id']}%",),
            planted=True,
        )
        self.clock.advance(60)
        voids = self.ov.voids()
        voids.request(row["p"], "qa-8", "not_defective", "Invented.", "QR-1")
        voids.confirm(row["p"], "qa-9")

    def report(self, **arguments):
        projection = load(self.d.db, self.d.planted_db)
        report = build(projection, self.d.config, self.d.planted_db, **arguments)
        return projection, report, Text(html.render(report)).text


@pytest.fixture
def weeks(make):
    return Weeks(make(0.5))


@pytest.mark.req("REQ-067")
def test_with_no_session_on_record_it_says_not_checked_and_never_zero(weeks):
    weeks.decide(weeks.submit(), "r-1")
    _, report, page = weeks.report()
    standing = report.queues[0].standing
    assert standing.without_pass is None and standing.decided >= 1
    assert NO_PASS + NOT_CHECKED in page and NO_PASS + "0" not in page
    assert ADVICE not in page
    assert OTHER + f"0 of {standing.decided}" in page


@pytest.mark.req("REQ-067")
def test_every_decision_is_judged_as_status_judged_it_then(weeks):
    pool = load_pool(weeks.ov, range(48))
    waiting = weeks.submit()  # proposed under version 1, decided after the change
    also_waiting = weeks.submit()
    weeks.decide(weeks.submit(), "r-1")  # before any session
    caught = weeks.qualify("r-1", pool[:10], miss=2)
    weeks.decide(weeks.submit(), "r-1")  # holds a pass
    weeks.decide(weeks.submit(), "r-2")  # never sat
    weeks.void_one_of(caught)
    weeks.decide(weeks.submit(), "r-1")  # the pass lapsed with the void
    caught = weeks.qualify("r-1", pool[10:20], miss=2)
    weeks.decide(weeks.submit(), "r-1")
    weeks.void_one_of(caught)  # a later void leaves the earlier decision as it was
    weeks.ov.register_system(prompt_version="2")
    weeks.decide(waiting, "r-1", old_version=True)  # the change lapsed everyone
    weeks.qualify("r-1", pool[20:30])
    weeks.decide(weeks.submit(), "r-1")
    weeks.decide(also_waiting, "r-1", old_version=True)  # a pass, but an older item

    projection, report, page = weeks.report()
    found = {
        r.item_id: (r.at_decision.without_pass, r.at_decision.other_version)
        for r in projection.records
        if r.decided
    }
    assert found == weeks.expected
    without = sum(no_pass for no_pass, _ in weeks.expected.values())
    other = sum(old for _, old in weeks.expected.values())
    assert 0 < without < len(found) and 0 < other < len(found)
    # Both answers occur among the old items, and planted items among all of them.
    assert {no_pass for no_pass, old in weeks.expected.values() if old} == {True, False}
    assert any(r.planted and r.decided for r in projection.records)
    standing = report.queues[0].standing
    assert (standing.decided, standing.without_pass, standing.other_version) == (
        len(found),
        without,
        other,
    )
    assert NO_PASS + f"{without} of {len(found)}" in page
    assert OTHER + f"{other} of {len(found)}" in page
    assert ADVICE in page and "ReviewProof reports this and blocks nobody." in page
    assert "r-1" not in page and "r-2" not in page
    metrics = {row["metric"] for row in rows(report)}
    assert not any("standing" in name or "without_pass" in name for name in metrics)
    assert not any("qualif" in check.rule for check in report.queues[0].checks)


@pytest.mark.req("REQ-067")
def test_it_is_zero_when_everyone_deciding_held_a_pass(weeks):
    pool = load_pool(weeks.ov, range(12))
    weeks.qualify("r-1", pool[:10])
    weeks.decide(weeks.submit(), "r-1")
    _, report, page = weeks.report()
    standing = report.queues[0].standing
    assert (standing.without_pass, standing.other_version) == (0, 0)
    assert NO_PASS + f"0 of {standing.decided}" in page and ADVICE not in page


@pytest.mark.req("REQ-067")
def test_the_figures_cover_the_report_period(weeks):
    pool = load_pool(weeks.ov, range(12))
    weeks.decide(weeks.submit(), "r-1")
    weeks.qualify("r-1", pool[:10])
    weeks.clock.advance(7 * 24 * 3600)
    since = weeks.clock.now
    weeks.decide(weeks.submit(), "r-1")
    _, whole, _ = weeks.report()
    _, later, _ = weeks.report(since=since)
    assert whole.queues[0].standing.without_pass > 0
    assert later.queues[0].standing.without_pass == 0
    assert 0 < later.queues[0].standing.decided < whole.queues[0].standing.decided


def _event(number, kind, queue, system, reviewer=None, item_id=None, decision=None, **data):
    return {
        "event_id": number,
        "type": kind,
        "queue_id": queue,
        "system_id": system,
        "reviewer_id": reviewer,
        "item_id": item_id,
        "decision": decision,
        "data": data,
    }


def test_a_log_with_no_first_version_for_a_queue_is_read_from_its_first_use():
    """Releases up to 0.2.0 logged none for a queue whose version another queue already had."""
    criteria = {"min_caught": 1, "max_false_rejects": 0}
    events = [
        _event(1, "qualification_started", QUEUE, "a", "r-1", session_id="s",
               criteria=criteria, items=[{"item_id": "q"}]),
        _event(2, "qualification_finished", QUEUE, "a", "r-1", session_id="s", passed=True),
        _event(3, "submitted", QUEUE, "a", item_id="x"),
        _event(4, "decided", QUEUE, "a", "r-1", "x", "approve"),
        _event(5, "submitted", "second", "a", item_id="y"),
        _event(6, "decided", "second", "a", "r-1", "y", "approve"),
    ]  # fmt: skip
    found, with_sessions = at_decisions(events, Records(session_items={"q": None}))
    assert found["x"] == AtDecision(without_pass=False, other_version=False)
    # A pass is for one queue.
    assert found["y"] == AtDecision(without_pass=True, other_version=False)
    assert with_sessions == {QUEUE}


def test_a_work_item_labelled_with_a_version_not_on_record_shows_as_such():
    """What release 0.2.0 could log when a process left open submitted old-version work."""
    events = [
        _event(1, "context_registered", QUEUE, "new"),
        _event(2, "submitted", QUEUE, "old", item_id="x"),
        _event(3, "decided", QUEUE, "old", "r-1", "x", "approve"),
    ]
    found, with_sessions = at_decisions(events, Records())
    assert found["x"].other_version and with_sessions == frozenset()


def _sit_and_miss(weeks, reviewer, ids, miss):
    """One whole session, with ``miss`` defects approved."""
    sessions = weeks.ov.qualification()
    session = sessions.start(reviewer, plan(ids))
    missed = {i.token for i in [i for i in session.items if not is_correct(i.payload)][:miss]}
    for one in session.items:
        reject = not is_correct(one.payload) and one.token not in missed
        sessions.answered(one.token, reviewer, "reject" if reject else "approve")
    return sessions.finish(session.session_id)


@pytest.mark.req("REQ-067")
def test_a_failed_session_gives_no_pass(weeks):
    pool = load_pool(weeks.ov, range(12))
    assert not _sit_and_miss(weeks, "r-3", pool[:10], miss=3).passed
    weeks.decide(weeks.submit(), "r-3")
    projection, report, _ = weeks.report()
    assert all(no_pass for no_pass, _ in weeks.expected.values())
    assert report.queues[0].standing.without_pass == len(weeks.expected) > 0


@pytest.mark.req("REQ-034", "REQ-067")
def test_a_pass_from_before_the_version_changed_and_changed_back_does_not_count(weeks):
    """The version matches again. Only the changes since the session lapse the pass."""
    pool = load_pool(weeks.ov, range(12))
    weeks.qualify("r-1", pool[:10])
    weeks.ov.register_system(prompt_version="2")
    weeks.ov.register_system(prompt_version="1")
    weeks.decide(weeks.submit(), "r-1")
    _, report, _ = weeks.report()
    assert all(no_pass and not old for no_pass, old in weeks.expected.values())
    assert report.queues[0].standing.without_pass == len(weeks.expected) > 0


@pytest.mark.req("REQ-034", "REQ-067")
def test_a_pass_release_0_2_0_recorded_under_an_old_version_counts_nowhere(weeks, monkeypatch):
    """ADR-013, case 1c, as such a database holds it: a session started **after** the change,
    under the old version. This release cannot write one, but must read one rightly.
    """
    pool = load_pool(weeks.ov, range(12))
    old_version = weeks.ov._version_on_record()
    weeks.ov.register_system(prompt_version="2")
    with monkeypatch.context() as as_0_2_0:
        as_0_2_0.setattr(weeks.ov, "_settings_match_record", lambda: True)
        as_0_2_0.setattr(weeks.ov, "_version_on_record", lambda: old_version)
        sessions = weeks.ov.qualification()
        session = sessions.start("r-1", plan(pool[:10]))
    for one in session.items:
        sessions.answered(one.token, "r-1", "approve" if is_correct(one.payload) else "reject")
    assert sessions.finish(session.session_id).passed
    assert sessions.status("r-1").status is QualificationStatus.REQUALIFICATION_REQUIRED
    [row] = weeks.d.query("SELECT qualification_status AS s FROM reviewers")
    assert row["s"] != "qualified"
    weeks.decide(weeks.submit(), "r-1")
    _, report, _ = weeks.report()
    assert all(no_pass for no_pass, _ in weeks.expected.values())
    assert report.queues[0].standing.without_pass == len(weeks.expected) > 0
    assert weeks.d.verify().ok
