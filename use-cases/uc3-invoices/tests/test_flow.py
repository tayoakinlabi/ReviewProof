"""The paused agent: what happens when things go in an unwelcome order, or go wrong."""

import asyncio
import json
import os
import random
import subprocess
import sys

import pytest
from agents import Runner, RunState
from agents.exceptions import UserError
from reviewproof import Oversight
from reviewproof.adapters.tool import NOT_APPROVED, ReviewPending
from reviewproof.errors import TransitionError
from reviewproof.simulator import Profile, SimulatedReviewer

from uc3 import app, stages
from uc3.agent import InvoiceAgent
from uc3.desk import REVIEWERS, Desk
from uc3.reviewers import AI_TEXT, InvoiceReviewer

NOW = "2026-11-23T07:00:00.000000Z"


class Case:
    """One paused invoice that brought a planted ticket with it. Only these tests look at
    which ticket is which: the application never does.
    """

    def __init__(self, run):
        self.run = run
        self.desk = Desk(run.desk)
        # A planted share of 0.5 releases a planted item with every submission.
        self.settings = app.config(planted_rate=0.5)
        self.proposal = stages.week_cases(stages.SEED, [1])[0][0]
        self.id = self.proposal["invoice_ref"]
        self.agent = self.new_agent()
        self.desk.add_run(self.id)
        asyncio.run(self.agent.start(self.id, "PAY-000001", self.proposal))
        tickets = [t for r in REVIEWERS for t in self.desk.waiting_tickets(r)]
        self.real = next((t, p) for t, p in tickets if p == self.proposal)
        self.planted = next(((t, p) for t, p in tickets if p != self.proposal), None)

    def new_agent(self, write=None):
        """As a new program would build it: nothing kept in memory."""
        return InvoiceAgent(
            self.run, self.desk, lambda: NOW, random.Random(1), write, config=self.settings
        )

    def decide(self, ticket, decision="approve", note=None):
        token, payload = ticket
        final = None
        if decision == "edit":
            final = {**payload, "summary": f"{payload['summary']} {note}"}
        [(reviewer,)] = self.desk.query("SELECT reviewer FROM tickets WHERE token = ?", (token,))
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

    def resume(self, write=None):
        return asyncio.run(self.new_agent(write).resume(self.id))

    def resume_from(self, saved):
        """Resume from a state that was saved earlier, bypassing the store."""
        agent = self.new_agent()

        async def go():
            built = agent.build(self.id)
            state = await RunState.from_json(built, saved)
            agent.review.apply_decisions(state, self.id)
            await Runner.run(built, state)

        asyncio.run(go())

    def saved(self):
        return self.agent.store.load(self.id)

    def payments(self):
        return self.run.finance_system().records()

    def told(self):
        return set(self.agent.store.tool_replies(self.id))


@pytest.fixture
def case(new_run, tmp_path):
    return Case(new_run(tmp_path / "run"))


def cause_of(error) -> BaseException:
    assert isinstance(error.value, UserError)  # the SDK wraps what a tool raises
    return error.value.__cause__


def test_a_pair_goes_to_one_reviewer(case):
    assert case.planted is not None
    owners = {r for (r,) in case.desk.query("SELECT reviewer FROM tickets")}
    assigned = [r for (r,) in case.desk.query("SELECT reviewer FROM assignments")]
    assert len(owners) == 1 and assigned == list(owners)


def test_reviewers_take_turns_and_each_ticket_goes_to_whose_turn_it_is(case):
    second = stages.week_cases(stages.SEED, [2])[0][1]
    case.desk.add_run(second["invoice_ref"])
    asyncio.run(case.agent.start(second["invoice_ref"], "PAY-000002", second))
    tickets = case.desk.query("SELECT payload, reviewer FROM tickets")
    owner = {json.loads(payload)["invoice_ref"]: reviewer for payload, reviewer in tickets}
    assert owner[case.id] == REVIEWERS[0]
    assert owner[second["invoice_ref"]] == REVIEWERS[1]
    assert {r for _, r in tickets} == set(REVIEWERS)


def test_a_decision_by_someone_the_ticket_was_not_for_is_accepted_and_counted(case):
    """ISSUES.md, I-7. Still accepted, which is why the week is checked for it. The report
    now counts a planted item shown to someone else.
    """
    [(owner,)] = case.desk.query("SELECT DISTINCT reviewer FROM tickets")
    other = next(r for r in REVIEWERS if r != owner)
    with Oversight(case.settings, app.QUEUE, case.run.db, case.run.planted_db) as oversight:
        for token, _ in (case.real, case.planted):
            oversight.shown(token, other)
            oversight.decided(token, other, "approve")
    app.rp("verify", *case.run.databases)  # raises if it fails
    report = case.run.folder / "report.html"
    app.rp(
        "report",
        "--config",
        app.SETTINGS,
        *case.run.databases,
        "--individuals",
        "--format",
        "html",
        "--out",
        report,
    )
    page = report.read_text(encoding="utf-8")
    assert other in page
    assert "reviewer named for them: <strong>1 (1 of 1 planted items" in page


def test_a_simulated_edit_changes_only_what_the_ai_wrote():
    """Without ``reword``, the package's simulator rewords the longest text, which can be
    the carrier's note.
    """
    proposal = {**stages.week_cases(stages.SEED, [1])[0][0], "carrier_note": "A note. " * 100}
    always = Profile("always edits", 10, 0.1, 1.0, edit_real=1.0)

    plain = SimulatedReviewer("r-301", always, [], random.Random(1))
    assert plain.judge(proposal)[1]["carrier_note"] != proposal["carrier_note"]

    decision, final = InvoiceReviewer("r-301", always, [], random.Random(1)).judge(proposal)
    changed = [name for name in proposal if final[name] != proposal[name]]
    assert decision.value == "edit" and len(changed) == 1 and changed[0] in AI_TEXT


# ----------------------------------------------------------------- resuming


def test_resuming_before_a_decision_pays_nothing(case):
    assert case.resume() == "waiting"
    assert case.payments() == [] and case.told() == set()


def test_approving_the_call_without_a_review_pays_nothing(case):
    """The recorded decision is what counts, not what the application approves."""
    agent = case.new_agent()

    async def forged():
        built = agent.build(case.id)
        state = await RunState.from_json(built, case.saved())
        for item in state.get_interruptions():
            state.approve(item, always_approve=False)
        await Runner.run(built, state)

    with pytest.raises(UserError) as error:
        asyncio.run(forged())
    assert isinstance(cause_of(error), ReviewPending)
    assert case.payments() == []
    # The real review still works afterwards.
    case.decide(case.real)
    assert case.resume() == "finished" and len(case.payments()) == 1


def test_a_decision_on_the_planted_item_alone_resumes_nothing(case):
    case.decide(case.planted)
    assert case.resume() == "waiting" and case.payments() == []


def test_resuming_again_from_the_newest_state_pays_no_second_time(case):
    case.decide(case.real)
    assert case.resume() == "finished"
    assert case.resume() == "waiting"
    assert len(case.payments()) == 1


def test_resuming_from_an_older_state_is_refused_and_pays_no_second_time(case):
    old = case.saved()
    case.decide(case.real)
    case.resume()
    with pytest.raises(UserError) as error:
        case.resume_from(old)
    assert isinstance(cause_of(error), TransitionError)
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
    assert case.resume() == "finished"
    [payment] = case.payments()
    assert payment["fields"]["summary"] == f"{case.proposal['summary']} REAL"
    [reply] = case.told()
    assert "Done, with changes a reviewer made to: summary" in reply


@pytest.mark.parametrize("planted_decision", ["approve", "edit"])
def test_whatever_is_done_with_the_planted_item_it_pays_nothing(case, planted_decision):
    case.decide(case.planted, planted_decision, "PLANTED")
    case.decide(case.real, "reject")
    assert case.resume() == "finished"
    assert case.payments() == []
    assert case.told() == {NOT_APPROVED}


# ----------------------------------------------------------------- failures


def test_a_failed_payment_stops_the_run_and_is_not_tried_again(case):
    case.decide(case.real)
    calls = []

    def failing(record_id, **fields):
        calls.append(record_id)
        raise ConnectionError("the finance system is down")

    # The resume program records the failure for a person, and goes on to other runs.
    failed = stages.resume(case.run, 0, stages.SEED, write=failing)
    assert failed == [case.id] and calls == ["PAY-000001"]
    assert case.desk.query("SELECT state, problem FROM runs") == [("failed", "ConnectionError")]
    assert stages.resume(case.run, 1, stages.SEED, write=failing) == [] and len(calls) == 1
    # Even a person resuming it cannot make the write function run again.
    with pytest.raises(UserError) as error:
        case.resume()
    assert isinstance(cause_of(error), TransitionError)
    assert "already been requested" in str(cause_of(error))
    assert len(calls) == 1 and case.payments() == []


def test_a_failure_before_the_payment_recovers_on_the_next_resume(case, monkeypatch):
    case.decide(case.real, "edit", "REAL")
    real_edit_for = Desk.edit_for

    def unavailable(desk, key, proposal):
        raise ConnectionError("the edits cannot be read")

    monkeypatch.setattr(Desk, "edit_for", unavailable)
    with pytest.raises(UserError) as error:
        case.resume()
    assert isinstance(cause_of(error), ConnectionError)
    assert case.payments() == []
    monkeypatch.setattr(Desk, "edit_for", real_edit_for)
    assert case.resume() == "finished"
    [payment] = case.payments()
    assert payment["fields"]["summary"].endswith(" REAL")


def test_the_finance_system_refuses_reserved_numbers_and_repeats(tmp_path):
    system = app.FinanceSystem(tmp_path / "payments.jsonl", "rp-reserved-")
    for record_id in ("rp-reserved-abc", "RP-Reserved-abc"):
        with pytest.raises(PermissionError):
            system.post_payment(record_id, amount_to_pay="1.00")
    assert system.records() == []
    system.post_payment("PAY-1", amount_to_pay="1.00")
    with pytest.raises(ValueError, match="already exists"):
        system.post_payment("PAY-1", amount_to_pay="1.00")
    assert len(system.records()) == 1


# ----------------------------------------------------------------- what leaves the computer

PROBE = """
import os, sys
from pathlib import Path
from uc3 import app, stages
from agents import set_tracing_disabled
run = app.Run(Path(sys.argv[1]))
app.turn_tracing_off()
app.refuse_other_computers(run.connections)
if sys.argv[2] == "tracing on":
    del os.environ["OPENAI_AGENTS_DISABLE_TRACING"]
    set_tracing_disabled(False)
stages.intake(run, 0, stages.SEED, [3])
"""


@pytest.mark.parametrize("tracing", ["tracing off", "tracing on"])
def test_the_block_catches_tracing_when_it_is_on_and_nothing_is_tried_when_off(
    new_run, tmp_path, tracing
):
    """In a new program, with a key that is not a key. The block refuses whatever is tried,
    and no proxy is used, so nothing is sent either way.
    """
    run = new_run(tmp_path / "run")
    environment = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    environment |= {"OPENAI_API_KEY": "not-a-real-key", "NO_PROXY": "*"}
    done = subprocess.run(
        [sys.executable, "-c", PROBE, str(run.folder), tracing],
        cwd=app.PROJECT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    tried = set(run.connections.read_text("utf-8").split()) if run.connections.exists() else set()
    assert tried == ({"api.openai.com"} if tracing == "tracing on" else set())


def test_each_stage_turns_tracing_off_and_blocks_other_computers_first(
    monkeypatch, new_run, tmp_path
):
    from agents import set_tracing_disabled, trace

    run = new_run(tmp_path / "run")
    order = []
    monkeypatch.setattr(app, "turn_tracing_off", lambda: order.append("off"))
    monkeypatch.setattr(app, "refuse_other_computers", lambda log: order.append(log))
    monkeypatch.setattr(stages, "intake", lambda *a: order.append("intake"))
    assert stages.main(["intake", str(run.folder), "--day", "0"]) == 0
    assert order == ["off", run.connections, "intake"]
    monkeypatch.undo()
    # And what it calls does turn tracing off.
    set_tracing_disabled(False)
    try:
        app.turn_tracing_off()
        assert os.environ["OPENAI_AGENTS_DISABLE_TRACING"] == "1"
        with trace("probe") as made:
            assert type(made).__name__ == "NoOpTrace"
    finally:
        set_tracing_disabled(True)


@pytest.mark.parametrize("host", ["api.openai.com", "192.0.2.1"])
def test_the_block_refuses_other_computers_and_records_it(tmp_path, host):
    import socket

    log = tmp_path / "connections.log"
    app.refuse_other_computers(log)
    with pytest.raises(app.NetworkRefused):
        socket.getaddrinfo(host, 443) if host.endswith(".com") else socket.socket().connect(
            (host, 443)
        )
    assert log.read_text("utf-8").split() == [host]
    assert socket.getaddrinfo("localhost", 80)


def test_a_day_runs_without_any_connection(new_run, tmp_path):
    run = new_run(tmp_path / "day")
    stages.intake(run, 0, stages.SEED, [10])
    stages.review(run, 0, stages.SEED)
    assert stages.resume(run, 0, stages.SEED) == []
    assert run.finance_system().records() and not run.connections.exists()
