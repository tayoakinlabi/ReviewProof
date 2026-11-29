"""Who may review: the application's checks, and what ReviewProof does (ISSUES.md)."""

import json
import random
import re
import shutil

import pytest
from helpers import Case, context_records, sit, status
from reviewproof import Item, OversightError
from reviewproof.qualification import PlanError
from reviewproof.simulator import CAREFUL, SimulatedClock

from uc4 import app, qualify, stages, story
from uc4.agent import TARGET
from uc4.audit import Audit
from uc4.checks import _query
from uc4.desk import Desk, NobodyQualified
from uc4.reviewers import KitchenReviewer


def day_step(kind, day=0):
    return story.Step(f"{kind}-{day}", kind, day, {"intake": 7, "review": 9, "resume": 18}[kind])


# ----------------------------------------------------------------- sessions


def test_a_pass_a_fail_and_a_retake(new_run):
    run = new_run()
    assert sit(run, "r-401", "A", 0, miss=(1,)).passed  # exactly the mark
    failed = sit(run, "r-403", "A", 1, miss=(1, 2))
    assert not failed.passed and failed.caught == 8
    assert status(run, "r-403") == "not_qualified"
    with run.open_oversight() as oversight, pytest.raises(PlanError, match="has met these"):
        oversight.qualification().start("r-403", qualify.plan("A", 2, app.pool()))
    assert sit(run, "r-403", "B", 3).passed and status(run, "r-403") == "qualified"
    assert run.kitchen_system().records() == []


def test_voiding_ends_only_a_pass_that_needed_the_voided_one(new_run):
    run = new_run()
    sit(run, "r-401", "A", 0)  # 10 of 10
    sit(run, "r-402", "A", 1, miss=(2,))  # 9 of 10
    stages.void_qualification(run, story.step("void-qualification"))
    assert status(run, "r-401") == "qualified"
    assert status(run, "r-402") == "requalification_required"
    assert Audit(run).qualified_after[-1] == {"r-401"}


def test_voiding_one_that_a_reviewer_missed_leaves_their_pass(new_run):
    run = new_run()
    sit(run, "r-402", "A", 1, miss=(5,))
    stages.void_qualification(run, story.step("void-qualification"))
    assert status(run, "r-402") == "qualified"
    assert Audit(run).qualified_after[-1] == {"r-402"}


def test_a_new_version_lapses_every_pass_until_a_new_session(new_run):
    run = new_run()
    sit(run, "r-401", "A", 0)
    stages.new_version(run, story.step("new-version"))
    assert status(run, "r-401") == "requalification_required"
    assert Audit(run).qualified_after[-1] == set()
    assert sit(run, "r-401", "D", 5).passed and status(run, "r-401") == "qualified"
    assert context_records(run) == 2 and Audit(run).qualified_after[-1] == {"r-401"}


# ----------------------------------------------------------------- the application's checks


def test_with_nobody_qualified_no_order_is_sent_to_review(new_run, capsys):
    run = new_run()
    stages.intake(run, day_step("intake"), stages.SEED, (2,))
    assert Desk(run.desk).query("SELECT * FROM tickets") == []
    assert "Nobody is qualified" in capsys.readouterr().err
    with pytest.raises(NobodyQualified):
        Desk(run.desk).reviewer_for('["run", "call-1"]')


def test_only_the_qualified_are_given_new_orders(new_run):
    run = new_run()
    sit(run, "r-402", "A", 1)
    stages.intake(run, day_step("intake"), stages.SEED, (4,))
    desk = Desk(run.desk)
    assert desk.query("SELECT DISTINCT named FROM assignments") == [("r-402",)]
    assert desk.query("SELECT DISTINCT holder FROM tickets") == [("r-402",)]


def test_orders_go_to_the_qualified_in_turn(new_run):
    run = new_run()
    sit(run, "r-401", "A", 0)
    sit(run, "r-403", "A", 1)
    stages.intake(run, day_step("intake"), stages.SEED, (4,))
    named = [n for (n,) in Desk(run.desk).query("SELECT named FROM assignments ORDER BY rowid")]
    assert named == ["r-401", "r-403", "r-401", "r-403"]


def test_each_waiting_ticket_is_handed_over_alone_and_the_first_name_is_kept(new_run):
    case = Case(new_run())
    assert len(case.tickets()) == 2
    assert case.desk.hand_over(["r-402", "r-403"]) == 0
    assert case.desk.query("SELECT named FROM assignments") == [("r-401",)]
    assert len(case.desk.waiting_tickets("r-402")) == 1
    assert len(case.desk.waiting_tickets("r-403")) == 1
    assert case.desk.waiting_tickets("r-401") == []
    assert case.desk.query("SELECT old, new FROM handovers ORDER BY rowid") == [
        ("r-401", "r-402"),
        ("r-401", "r-403"),
    ]
    given = case.desk.query("SELECT reviewer FROM given")
    assert sorted(r for (r,) in given) == ["r-401", "r-401", "r-402", "r-403"]


def test_no_key_is_kept_with_a_ticket(new_run):
    case = Case(new_run())
    case.desk.hand_over(["r-402", "r-403"])
    for table in ("tickets", "handovers", "given"):
        columns = {row[1] for row in case.desk.query(f"PRAGMA table_info({table})")}
        assert columns and "key" not in columns, table
        values = {str(v) for row in case.desk.query(f"SELECT * FROM {table}") for v in row}
        assert case.key() not in values, table


def test_a_pair_split_between_two_people_resumes_and_writes_once(new_run):
    case = Case(new_run())
    case.desk.hand_over(["r-402", "r-403"])
    holders = dict(case.desk.query("SELECT token, holder FROM tickets"))
    assert holders[case.real[0]] != holders[case.planted[0]]
    case.decide(case.planted, reviewer=holders[case.planted[0]])
    assert case.resume() == "waiting" and case.written() == []
    case.decide(case.real, reviewer=holders[case.real[0]])
    assert case.resume() == "finished" and len(case.written()) == 1


def test_a_repeated_submission_does_not_take_a_passed_on_ticket_back(new_run):
    case = Case(new_run())
    case.desk.hand_over(["r-402", "r-403"])
    tickets = "SELECT token, holder FROM tickets ORDER BY rowid"
    given = "SELECT token, reviewer FROM given ORDER BY rowid"
    before = case.desk.query(tickets), case.desk.query(given)
    case.agent.tool.submit(case.key(), {**case.order, TARGET: "KIT-000001"})
    assert (case.desk.query(tickets), case.desk.query(given)) == before


def test_a_holder_still_qualified_keeps_their_tickets(new_run):
    case = Case(new_run())
    assert case.desk.hand_over(["r-402", "r-401"]) == 0
    assert case.desk.query("SELECT DISTINCT holder FROM tickets") == [("r-401",)]
    assert case.desk.query("SELECT * FROM handovers") == []


def test_with_nobody_to_take_them_tickets_are_held(new_run):
    case = Case(new_run())
    assert case.desk.hand_over([]) == 2
    assert case.desk.query("SELECT DISTINCT holder FROM tickets") == [("r-401",)]
    assert case.desk.query("SELECT tickets FROM held") == [(2,)]


def _reviewer(oversight, name="r-401"):
    return KitchenReviewer(name, CAREFUL, oversight.planted.all(), random.Random(1))


def _events(run):

    return [
        kind
        for (kind,) in _query(
            run.db, "SELECT type FROM events WHERE type IN ('shown', 'decided') ORDER BY event_id"
        )
    ]


def test_an_unqualified_reviewer_is_shown_nothing(new_run):
    case = Case(new_run())
    clock = SimulatedClock(app.at(story.DAYS[0], 9))
    token, payload = case.real
    with case.run.open_oversight(clock=clock) as oversight:
        done = stages.decide(
            oversight, case.desk, token, payload, "r-401", _reviewer(oversight), clock, 0
        )
    assert done is False and _events(case.run) == []


def test_the_check_is_made_again_before_the_decision_is_recorded(new_run, monkeypatch):
    case = Case(new_run())
    answers = iter([True, False])  # qualified when shown, not by the time of deciding
    monkeypatch.setattr(qualify, "is_qualified", lambda *a: next(answers))
    clock = SimulatedClock(app.at(story.DAYS[0], 9))
    token, payload = case.real
    with case.run.open_oversight(clock=clock) as oversight:
        done = stages.decide(
            oversight, case.desk, token, payload, "r-401", _reviewer(oversight), clock, 0
        )
    assert done is False and _events(case.run) == ["shown"]


def test_review_gives_the_unqualified_nothing_and_hands_their_tickets_on(new_run):
    run = new_run()
    sit(run, "r-401", "A", 0)
    sit(run, "r-402", "A", 1, miss=(2,))
    stages.intake(run, day_step("intake"), stages.SEED, (4,))
    stages.void_qualification(run, story.step("void-qualification"))  # ends r-402's pass
    stages.review(run, day_step("review"), stages.SEED)
    desk = Desk(run.desk)
    assert desk.query("SELECT DISTINCT decided_by FROM tickets") == [("r-401",)]
    assert desk.query("SELECT DISTINCT old, new FROM handovers") == [("r-402", "r-401")]
    audit = Audit(run)
    assert audit.live_actions_by_the_unqualified() == []
    given = desk.query("SELECT * FROM given")
    # r-402 was qualified when first given tickets: each hand-out is judged at its time.
    assert {r for _, r, _ in given} == {"r-401", "r-402"}
    assert audit.hand_outs_to_the_unqualified(given) == []


def test_the_audit_reports_a_hand_out_made_after_a_pass_ended_only(new_run):
    run = new_run()
    sit(run, "r-402", "A", 1, miss=(2,))
    before = stages.log_position(run)
    stages.void_qualification(run, story.step("void-qualification"))
    audit = Audit(run)
    assert audit.hand_outs_to_the_unqualified([("t", "r-402", before)]) == []
    after = stages.log_position(run)
    assert audit.hand_outs_to_the_unqualified([("t", "r-402", after)]) == [("t", "r-402", after)]


def test_the_audit_notices_when_the_applications_check_is_broken(new_run, monkeypatch):
    run = new_run()
    sit(run, "r-401", "A", 0)
    monkeypatch.setattr(qualify, "roster", lambda oversight: list(app.REVIEWERS))
    monkeypatch.setattr(qualify, "is_qualified", lambda oversight, reviewer: True)
    stages.intake(run, day_step("intake"), stages.SEED, (6,))
    stages.review(run, day_step("review"), stages.SEED)
    audit = Audit(run)
    wrong = audit.live_actions_by_the_unqualified()
    assert {reviewer for _, _, reviewer in wrong} == {"r-402", "r-403"}
    assert audit.hand_outs_to_the_unqualified(Desk(run.desk).query("SELECT * FROM given"))
    # Q-2, changed: ReviewProof recorded it all, and its report now counts it.
    app.rp("verify", *run.databases)
    for kind in ("html", "csv"):
        out = run.folder / f"report.{kind}"
        app.rp(
            "report", "--config", run.settings, *run.databases, "--individuals",
            "--format", kind, "--out", out,
        )  # fmt: skip
        text = out.read_text(encoding="utf-8").lower()
        assert "r-403" in text
    page = (run.folder / "report.html").read_text(encoding="utf-8")
    counted = re.search(r"no pass that counted at the time: <strong>(\d+) of (\d+)", page)
    assert 0 < int(counted[1]) < int(counted[2])
    assert "check how your application enforces it" in page


# ----------------------------------------------------------------- what ReviewProof does


def old_settings(run, tmp_path):
    """A copy of the run's files as a process with out-of-date settings would see them."""
    folder = tmp_path / "old-settings"
    folder.mkdir()
    for name in (app.SETTINGS_NAME, app.SCHEMA_NAME):
        shutil.copy(run.folder / name, folder / name)
    return folder / app.SETTINGS_NAME


class OtherSettings(app.Run):
    """The same databases, opened with another settings file."""

    def __init__(self, run, settings):
        super().__init__(run.folder)
        self.settings = settings


def qualified_under_version_2(run, tmp_path):
    sit(run, "r-401", "A", 0)
    stale = old_settings(run, tmp_path)
    stages.new_version(run, story.step("new-version"))
    sit(run, "r-401", "D", 5)
    assert status(run, "r-401") == "qualified"
    return stale


def test_q1_fixed_opening_with_old_settings_cancels_nothing(new_run, tmp_path):
    run = new_run()
    stale = qualified_under_version_2(run, tmp_path)
    before = context_records(run)
    with OtherSettings(run, stale).open_oversight() as old:
        found = old.qualification().status("r-401")
    assert (found.status.value, found.settings_differ) == ("requalification_required", True)
    assert context_records(run) == before and status(run, "r-401") == "qualified"
    assert Audit(run).qualified_after[-1] == {"r-401"}


def test_q1_fixed_a_status_command_with_old_settings_cannot_answer(new_run, tmp_path):
    run = new_run()
    stale = qualified_under_version_2(run, tmp_path)
    before = context_records(run)
    with pytest.raises(RuntimeError, match="cannot say"):
        app.rp(
            "qualify", "status", "--queue", app.QUEUE, "--reviewer", "r-401", "--config", stale,
            *run.databases,
        )  # fmt: skip
    assert context_records(run) == before and status(run, "r-401") == "qualified"


def test_q1_opening_with_the_current_settings_changes_nothing(new_run, tmp_path):
    run = new_run()
    qualified_under_version_2(run, tmp_path)
    before = context_records(run)
    assert status(run, "r-401") == "qualified" and status(run, "r-401") == "qualified"
    assert context_records(run) == before


def test_q1b_fixed_old_work_from_a_process_left_open_is_recorded(new_run, tmp_path):
    run = new_run()
    sit(run, "r-401", "A", 0)
    old = OtherSettings(run, old_settings(run, tmp_path)).open_oversight()  # before the change
    try:
        stages.new_version(run, story.step("new-version"))
        sit(run, "r-401", "D", 5)
        before = context_records(run)
        old.submit(Item(payload=stages.week_orders(stages.SEED, [1])[0][0], target_id="KIT-1"))
        assert context_records(run) == before + 1  # the return to version 1
        assert status(run, "r-401") == "requalification_required"
    finally:
        old.close()


def test_q1c_fixed_a_process_left_open_starts_no_session_and_calls_nobody_qualified(
    new_run, tmp_path
):
    run = new_run()
    old = OtherSettings(run, old_settings(run, tmp_path)).open_oversight()  # before the change
    try:
        stages.new_version(run, story.step("new-version"))
        with pytest.raises(OversightError, match="no session was started"):
            qualify.sit(old, "r-402", qualify.plan("D", 5, app.pool()))
        sit(run, "r-402", "D", 5)
        assert status(run, "r-402") == "qualified"
        assert not qualify.is_qualified(old, "r-402")
        assert old.qualification().status("r-402").settings_differ
    finally:
        old.close()


def test_q3_an_old_versions_call_can_be_decided_and_run_by_someone_unqualified(new_run):
    case = Case(new_run())
    stages.new_version(case.run, story.step("new-version"))
    assert status(case.run, "r-401") != "qualified"
    case.decide(case.real)
    assert case.resume() == "finished" and len(case.written()) == 1


def test_a_session_item_is_never_a_live_planted_error(new_run):
    run = new_run()
    sit(run, "r-401", "A", 0)
    with run.open_oversight() as oversight:
        live = {
            json.dumps(d["payload"], sort_keys=True) for d in app.planted_files(app.LIVE_PLANTED)
        }
        session = oversight.qualification().start("r-402", qualify.plan("B", 3, app.pool()))
        assert not live & {json.dumps(dict(t.payload), sort_keys=True) for t in session.items}


def test_sessions_never_reach_the_agent_or_the_kitchen(new_run):
    run = new_run()
    sit(run, "r-401", "A", 0)
    assert not run.agent_state.exists() and not run.kitchen.exists()
