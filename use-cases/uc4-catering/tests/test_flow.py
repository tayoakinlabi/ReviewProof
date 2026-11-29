"""The paused agent: what happens when things go in an unwelcome order, or go wrong."""

import asyncio
import random
import socket

import pytest
from helpers import Case
from pydantic_ai import DeferredToolResults
from pydantic_ai.messages import ModelMessagesTypeAdapter
from reviewproof.adapters.pydantic_ai import RunStopped
from reviewproof.adapters.tool import NOT_APPROVED, ReviewPending
from reviewproof.errors import OversightError, TransitionError
from reviewproof.simulator import Profile, SimulatedReviewer

from uc4 import app, stages, story
from uc4.agent import PAUSE
from uc4.reviewers import AI_TEXT, KitchenReviewer


@pytest.fixture
def case(new_run):
    return Case(new_run())


def cause_of(stopped) -> BaseException:
    return stopped.value.__cause__


def test_a_run_pauses_and_nothing_is_written(case):
    assert case.planted is not None
    assert case.saved()[1] is not None and case.written() == [] and case.told() == set()


def test_resuming_before_a_decision_writes_nothing(case):
    assert case.resume() == "waiting"
    assert case.written() == [] and case.told() == set()


def test_a_decision_on_the_planted_item_alone_resumes_nothing(case):
    case.decide(case.planted)
    assert case.resume() == "waiting" and case.written() == []


def test_an_approved_order_is_written_once_and_the_model_told(case):
    case.decide(case.real)
    assert case.resume() == "finished"
    [record] = case.written()
    assert record["fields"] == case.order and record["record_id"] == "KIT-000001"
    assert case.told() == {"order sent to the kitchen"}


def test_resuming_again_from_what_was_saved_last_writes_no_second_time(case):
    case.decide(case.real)
    assert case.resume() == "finished"
    assert case.resume() == "finished"
    assert len(case.written()) == 1


def test_resuming_an_older_pause_is_refused_and_writes_no_second_time(case):
    old = case.saved()
    case.decide(case.real)
    case.resume()
    case.restore(old)
    with pytest.raises(RunStopped) as stopped:
        case.resume()
    assert isinstance(cause_of(stopped), TransitionError)
    assert "already been requested" in str(cause_of(stopped))
    assert len(case.written()) == 1


def test_approving_the_call_without_a_review_writes_nothing(case):
    """The recorded decision is what counts, not what the application approves."""
    messages, pause = case.saved()
    requests = PAUSE.validate_json(pause)
    forged = DeferredToolResults(approvals={p.tool_call_id: True for p in requests.approvals})

    async def go():
        await (
            case.new_agent()
            .build(case.id)
            .run(
                message_history=ModelMessagesTypeAdapter.validate_json(messages),
                deferred_tool_results=forged,
                deps={"run_id": case.id},
            )
        )

    with pytest.raises(RunStopped) as stopped:
        asyncio.run(go())
    assert isinstance(cause_of(stopped), ReviewPending)
    assert case.written() == []
    # The real review still works afterwards.
    case.decide(case.real)
    assert case.resume() == "finished" and len(case.written()) == 1


def test_after_a_rejection_the_model_hears_only_that(case):
    case.decide(case.real, "reject")
    assert case.resume() == "finished"
    assert case.written() == [] and case.told() == {NOT_APPROVED}


def test_an_edit_is_written_as_the_reviewer_left_it(case):
    case.decide(case.planted, "edit", "NOT FOR THE REAL ONE")
    case.decide(case.real, "edit", "Thank you.")
    assert case.resume() == "finished"
    [record] = case.written()
    assert record["fields"]["reply_to_client"] == f"{case.order['reply_to_client']} Thank you."
    [told] = case.told()
    assert "Done, with changes a reviewer made to" in told and "NOT FOR THE REAL" not in told


def test_the_edit_kept_last_for_the_planted_item_is_not_used(case):
    case.decide(case.real, "edit", "Thank you.")
    case.decide(case.planted, "edit", "NOT FOR THE REAL ONE")
    assert case.resume() == "finished"
    assert "NOT FOR THE REAL ONE" not in case.written()[0]["fields"]["reply_to_client"]


def _broken_kitchen(**fields):
    raise ConnectionResetError("the kitchen system did not answer")


def test_a_failed_write_is_not_tried_again(case):
    case.decide(case.real)
    day = story.Step("resume-x", "resume", 0, 18)
    assert stages.resume(case.run, day, stages.SEED, write=_broken_kitchen) == [case.id]
    assert case.desk.query("SELECT state, problem FROM runs") == [
        ("failed", "ConnectionResetError")
    ]
    assert stages.resume(case.run, day, stages.SEED) == []  # no longer on the paused list
    assert case.written() == []
    # Even a person resuming the stored pause cannot have it written: it was asked for once.
    with pytest.raises(RunStopped) as stopped:
        case.resume()
    assert "already been requested" in str(cause_of(stopped))
    assert case.written() == []


def test_a_failure_before_the_write_stops_the_run_and_a_later_resume_writes_once(case):
    """The adapter's guide says not to resume after RunStopped. Here nothing had been asked
    of the target system, and resuming the stored pause worked (ISSUES.md).
    """
    case.decide(case.real, "edit", "Thank you.")
    [row] = case.desk.query("SELECT key, shown, final FROM edits")
    case.desk.query("DELETE FROM edits")
    with pytest.raises(RunStopped) as stopped:
        case.resume()
    assert isinstance(cause_of(stopped), LookupError) and case.written() == []
    case.desk.query("INSERT INTO edits (key, shown, final) VALUES (?, ?, ?)", row)
    assert case.resume() == "finished" and len(case.written()) == 1


def test_the_resume_stage_records_a_stopped_run_and_leaves_it(case):
    case.decide(case.real, "edit", "Thank you.")
    case.desk.query("DELETE FROM edits")
    day = story.Step("resume-x", "resume", 0, 18)
    assert stages.resume(case.run, day, stages.SEED) == [case.id]
    assert case.desk.query("SELECT state, problem FROM runs") == [("failed", "LookupError")]


def test_a_new_reviewer_name_stops_the_resumed_run_and_the_first_one_restores_it(case):
    """ISSUES.md, Q-4. This is why the name given at submission is kept apart from who holds
    the ticket.
    """
    case.decide(case.real, reviewer="r-402")
    case.desk.query("UPDATE assignments SET named = 'r-402'")
    with pytest.raises(RunStopped) as stopped:
        case.resume()
    assert isinstance(cause_of(stopped), OversightError)
    assert "what differs now is the reviewer." in str(cause_of(stopped))
    assert "must give the same name every time" in str(cause_of(stopped))
    assert case.written() == []
    case.desk.query("UPDATE assignments SET named = 'r-401'")
    assert case.resume() == "finished" and len(case.written()) == 1


def test_a_ticket_decided_by_its_new_holder_resumes_when_the_first_name_is_kept(case):
    case.desk.hand_over(["r-402"])
    assert case.desk.query("SELECT named FROM assignments") == [("r-401",)]
    assert case.desk.query("SELECT DISTINCT holder FROM tickets") == [("r-402",)]
    case.decide(case.real, reviewer="r-402")
    assert case.resume() == "finished" and len(case.written()) == 1


ALWAYS_EDITS = Profile("always edits", 10, 0.1, 1.0, edit_real=1.0)


def test_a_simulated_edit_changes_only_the_reply():
    """Without ``reword``, the package's simulator rewords the longest text, which can be
    the client's message.
    """
    order = {**app.pool()[50], "client_message": "A long message. " * 20}
    plain = SimulatedReviewer("r-401", ALWAYS_EDITS, [], random.Random(1))
    assert plain.judge(order)[1]["client_message"] != order["client_message"]
    decision, final = KitchenReviewer("r-401", ALWAYS_EDITS, [], random.Random(1)).judge(order)
    assert decision.value == "edit"
    assert [name for name in order if final[name] != order[name]] == [AI_TEXT]


def test_other_computers_are_refused_and_recorded(tmp_path):
    saved = (socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo)
    log = tmp_path / "connections.log"
    app.refuse_other_computers(log)
    try:
        with pytest.raises(app.NetworkRefused):
            socket.getaddrinfo("example.invalid", 443)
        with socket.socket() as one, pytest.raises(app.NetworkRefused):
            one.connect(("192.0.2.1", 443))
        with socket.socket() as one, pytest.raises(app.NetworkRefused):
            one.connect_ex(("192.0.2.2", 443))
    finally:
        socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo = saved
    assert log.read_text(encoding="utf-8").splitlines() == [
        "example.invalid",
        "192.0.2.1",
        "192.0.2.2",
    ]


def test_the_kitchen_refuses_a_reserved_id_and_a_second_write(tmp_path):
    kitchen = app.KitchenSystem(tmp_path / "kitchen.jsonl", "rp-reserved-")
    with pytest.raises(PermissionError):
        kitchen.send_order("RP-RESERVED-0001", covers=1)
    kitchen.send_order("KIT-1", covers=1)
    with pytest.raises(ValueError, match="already exists"):
        kitchen.send_order("KIT-1", covers=2)
    assert len(kitchen.records()) == 1
