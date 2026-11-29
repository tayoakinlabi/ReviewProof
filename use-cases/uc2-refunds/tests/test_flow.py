"""The paused agent: what happens when things go in an unwelcome order, or go wrong."""

import json
import random
import socket

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from reviewproof import Oversight
from reviewproof.adapters.tool import NOT_APPROVED, ReviewPending
from reviewproof.errors import GuardError, TransitionError

from uc2 import agent, app, stages
from uc2.desk import Desk

NOW = "2026-11-16T07:00:00.000000Z"


class Case:
    """One paused case that brought a planted ticket with it. Only these tests look at which
    ticket is which: the application never does.
    """

    def __init__(self, run, saver, rate=0.5):
        self.run = run
        self.desk = Desk(self.run.desk)
        # A planted share of 0.5 releases a planted item with every submission.
        self.settings = app.config(planted_rate=rate)
        self.proposal = stages.week_cases(1, [1])[0][0]
        self.step = agent.make_step(
            self.run, self.desk, lambda: NOW, random.Random(1), config=self.settings
        )
        self.graph = agent.build(saver, self.step)
        self.config = agent.thread_config(self.proposal["case_id"])
        self.desk.add_run(self.proposal["case_id"])
        self.graph.invoke(agent.start_message("RF-000001", self.proposal), self.config)
        tickets = [
            (token, payload)
            for reviewer in ("r-201", "r-202")
            for token, payload in self.desk.waiting_tickets(reviewer)
        ]
        self.real = next((t, p) for t, p in tickets if p == self.proposal)
        self.planted = next(((t, p) for t, p in tickets if p != self.proposal), None)

    def decide(self, ticket, decision="approve", note=None):
        token, payload = ticket
        final = None
        if decision == "edit":
            final = {**payload, "summary": f"{payload['summary']} {note}"}
        reviewer = self.desk.query("SELECT reviewer FROM tickets WHERE token = ?", (token,))[0][0]
        with Oversight(self.settings, app.QUEUE, self.run.db, self.run.planted_db) as oversight:
            oversight.shown(token, reviewer)
            oversight.decided(token, reviewer, decision, final_payload=final)
            if decision == "reject":
                status = oversight.settle(token)
            else:
                status = oversight.settle(token, final or payload)
        if final is not None:
            self.desk.keep_edit(status.key, payload, final)
        self.desk.mark_decided(token)

    def resume(self):
        command = self.step.resume_command(self.graph, self.config)
        if command is None:
            return False
        self.graph.invoke(command, self.config)
        return True

    def payments(self):
        return self.run.payment_system().records()

    def told(self):
        messages = self.graph.get_state(self.config).values["messages"]
        return [m.content for m in messages if m.type == "tool"]


@pytest.fixture
def saver(tmp_path):
    with SqliteSaver.from_conn_string(str(tmp_path / "state.sqlite")) as saver:
        yield saver


@pytest.fixture
def case(new_run, tmp_path, saver):
    return Case(new_run(tmp_path / "run"), saver)


def test_a_pair_goes_to_one_reviewer(case):
    assert case.planted is not None
    owners = {r for (r,) in case.desk.query("SELECT reviewer FROM tickets")}
    assigned = [r for (r,) in case.desk.query("SELECT reviewer FROM assignments")]
    assert len(owners) == 1 and assigned == list(owners)


def test_reviewers_take_turns_and_each_ticket_goes_to_whose_turn_it_is(case):
    second = stages.week_cases(1, [2])[0][1]
    case.desk.add_run(second["case_id"])
    case.graph.invoke(
        agent.start_message("RF-000002", second), agent.thread_config(second["case_id"])
    )
    tickets = case.desk.query("SELECT payload, reviewer FROM tickets")
    owner = {json.loads(payload)["case_id"]: reviewer for payload, reviewer in tickets}
    assert owner[case.proposal["case_id"]] == "r-201"
    assert owner[second["case_id"]] == "r-202"
    assert {reviewer for _, reviewer in tickets} == {"r-201", "r-202"}


# ----------------------------------------------------------------- resuming


@pytest.mark.parametrize("forged", ["true", "by pause ID"])
def test_resuming_before_a_decision_makes_no_refund(case, forged):
    assert case.resume() is False  # nothing is offered
    value = True
    if forged != "true":
        value = {i.id: True for i in case.graph.get_state(case.config).interrupts}
    with pytest.raises(ReviewPending, match="has not been decided"):
        case.graph.invoke(Command(resume=value), case.config)
    assert case.payments() == []
    # The real review still works afterwards.
    case.decide(case.real)
    assert case.resume() is True
    assert len(case.payments()) == 1


def test_a_decision_on_the_planted_item_alone_resumes_nothing(case):
    case.decide(case.planted)
    assert case.resume() is False and case.payments() == []


def test_resuming_again_makes_no_second_refund(case):
    case.decide(case.real)
    command = case.step.resume_command(case.graph, case.config)
    case.graph.invoke(command, case.config)
    assert case.resume() is False
    case.graph.invoke(command, case.config)  # the same resume, sent again
    case.graph.invoke(None, case.config)
    assert len(case.payments()) == 1


# ----------------------------------------------------------------- pairs


@pytest.mark.parametrize("planted_decision", ["approve", "edit", "reject"])
@pytest.mark.parametrize("real_first", [True, False], ids=["real first", "planted first"])
def test_editing_the_real_item_makes_that_edit_whatever_happens_to_the_other(
    case, real_first, planted_decision
):
    decisions = [(case.real, "edit", "REAL"), (case.planted, planted_decision, "PLANTED")]
    for ticket, decision, note in decisions if real_first else reversed(decisions):
        case.decide(ticket, decision, note)
    assert case.resume() is True
    [payment] = case.payments()
    assert payment["fields"]["summary"] == f"{case.proposal['summary']} REAL"
    assert "Done, with changes a reviewer made to: summary" in case.told()[0]


@pytest.mark.parametrize("planted_decision", ["approve", "edit"])
def test_whatever_is_done_with_the_planted_item_it_makes_no_refund(case, planted_decision):
    case.decide(case.planted, planted_decision, "PLANTED")
    case.decide(case.real, "reject")
    assert case.resume() is True
    assert case.payments() == []
    assert case.told() == [NOT_APPROVED]


def test_keeping_only_the_latest_edit_breaks_the_run(case, monkeypatch):
    """ISSUES.md, I-1: why edits are kept with the content they were made to. It fails safely:
    nothing is made, but the approved action is lost.
    """

    def latest(desk, key, proposal):
        rows = desk.query(
            "SELECT final FROM edits WHERE key = ? ORDER BY edit_id DESC LIMIT 1", (key,)
        )
        return json.loads(rows[0][0])

    monkeypatch.setattr(Desk, "edit_for", latest)
    step = agent.make_step(case.run, case.desk, lambda: NOW, random.Random(1), config=case.settings)
    case.graph = agent.build(case.graph.checkpointer, step)
    case.step = step
    case.decide(case.real, "edit", "REAL")
    case.decide(case.planted, "edit", "PLANTED")
    with pytest.raises(GuardError, match="not the one that was approved"):
        case.resume()
    assert case.payments() == []


# ----------------------------------------------------------------- failures


def test_a_failed_refund_stops_the_run_and_is_never_tried_again(case, saver):
    case.decide(case.real)
    calls = []

    def failing(refund_id, **fields):
        calls.append(refund_id)
        raise ConnectionError("the payment system is down")

    # The resume program records the failure for a person, and goes on to other runs.
    case.run.agent_state = case.run.folder.parent / "state.sqlite"
    failed = stages.resume(case.run, 0, 1, write=failing)
    thread = case.proposal["case_id"]
    assert failed == [thread] and calls == ["RF-000001"]
    assert case.desk.query("SELECT state, problem FROM runs") == [("failed", "ConnectionError")]
    assert stages.resume(case.run, 1, 1, write=failing) == [] and len(calls) == 1

    # ISSUES.md, I-4: LangGraph still offers the failed pause. The guard refuses it, and the
    # write function is not called again.
    command = case.step.resume_command(case.graph, case.config)
    assert command is not None
    with pytest.raises(TransitionError, match="already been requested"):
        case.graph.invoke(command, case.config)
    assert len(calls) == 1 and case.payments() == []


def test_the_payment_system_refuses_reserved_numbers_and_repeats(tmp_path):
    system = app.PaymentSystem(tmp_path / "payments.jsonl", "rp-reserved-")
    for refund_id in ("rp-reserved-abc", "RP-Reserved-abc"):
        with pytest.raises(PermissionError):
            system.issue_refund(refund_id, refund_amount=1)
    assert system.records() == []
    system.issue_refund("RF-1", refund_amount=1)
    with pytest.raises(ValueError, match="already exists"):
        system.issue_refund("RF-1", refund_amount=1)
    assert len(system.records()) == 1


# ----------------------------------------------------------------- what leaves the computer


@pytest.mark.parametrize("name", app.TRACING)
def test_nothing_runs_with_tracing_turned_on(name, monkeypatch, tmp_path):
    monkeypatch.setenv(name, "true")
    with pytest.raises(SystemExit, match="tracing is turned on"):
        app.refuse_tracing()
    with pytest.raises(SystemExit):
        stages.main(["intake", str(tmp_path / "none"), "--day", "0"])
    assert not (tmp_path / "none").exists()


def test_tracing_settings_that_are_off_are_accepted():
    app.refuse_tracing(dict(zip(app.TRACING, ["", "false", "0", " "], strict=True)))


def test_a_day_runs_without_any_network_connection(new_run, tmp_path, monkeypatch):
    for name in app.TRACING:
        monkeypatch.delenv(name, raising=False)
    run = new_run(tmp_path / "day")
    attempts = []

    def refuse(*arguments, **keywords):
        attempts.append(arguments)
        raise AssertionError("a network connection was attempted")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    stages.intake(run, 0, 1, [10])
    stages.review(run, 0, 1)
    assert stages.resume(run, 0, 1) == []
    assert attempts == [] and run.payment_system().records()
