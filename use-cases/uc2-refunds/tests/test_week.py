"""A whole simulated week, run once, and proof that the checks on it can fail."""

import json
import shutil

import pytest

from uc2 import app, checks
from uc2.desk import Desk
from uc2.simulate import simulate


@pytest.fixture(scope="module")
def week(tmp_path_factory):
    return simulate(tmp_path_factory.mktemp("uc2") / "week").folder


@pytest.fixture
def copy(week, tmp_path):
    shutil.copytree(week, tmp_path / "copy")
    return app.Run(tmp_path / "copy")


def failed(run):
    return {what for what, holds, _ in checks.check(run.folder) if not holds}


def test_the_simulated_week_passes_every_check(week):
    results = checks.check(week)
    assert len(results) == 12
    assert [r for r in results if not r[1]] == []


def test_a_refund_made_differently_from_the_decision_is_noticed(copy):
    payments = copy.payment_system().records()
    payments[0]["fields"]["refund_amount"] += 1
    copy.payments.write_text("".join(json.dumps(p) + "\n" for p in payments), encoding="utf-8")
    assert "each approved or edited real refund made once, as decided; no rejected one" in failed(
        copy
    )


def test_a_planted_refund_is_noticed(copy):
    copy.payment_system().issue_refund("RF-999999", **app.planted_files()[0]["payload"])
    assert "no planted refund is made" in failed(copy)


def test_a_run_not_ended_or_resumed_twice_is_noticed(copy):
    Desk(copy.desk).query(
        "UPDATE runs SET resumed = 2 WHERE thread = (SELECT thread FROM runs LIMIT 1)"
    )
    assert "every paused run ended, resumed once" in failed(copy)


def test_a_missing_stage_is_noticed(copy):
    Desk(copy.desk).query("DELETE FROM stages WHERE name = 'resume' AND day = 4")
    assert "intake, review and resume each ran as their own program" in failed(copy)


@pytest.mark.parametrize("what", ["a ticket token", "a planted message"])
def test_something_planted_in_the_agents_saved_state_is_noticed(copy, what):
    if what == "a ticket token":
        [(secret,)] = Desk(copy.desk).query("SELECT token FROM tickets LIMIT 1")
    else:
        secret = app.planted_files()[0]["payload"]["customer_message"]
    # A file beside the checkpoint database, as SQLite's own journal files are.
    (copy.folder / "agent.sqlite-copy").write_bytes(b"\x00" + secret.encode() + b"\x00")
    assert "no ticket token or planted-only text in the agent's saved state or messages" in failed(
        copy
    )


def test_a_changed_head_is_noticed(copy):
    head = json.loads(copy.head.read_text(encoding="utf-8"))
    head["head_hash"] = "0" * 64
    copy.head.write_text(json.dumps(head), encoding="utf-8")
    assert "rp verify passes against the head exported earlier" in failed(copy)


def test_an_edit_to_what_came_in_is_noticed(copy):
    notes = copy.decisions.read_text(encoding="utf-8").splitlines()
    index, note = next(
        (i, n) for i, n in enumerate(map(json.loads, notes)) if n["decision"] == "edit"
    )
    note["final"]["customer_message"] += " changed"
    notes[index] = json.dumps(note)
    copy.decisions.write_text("\n".join(notes) + "\n", encoding="utf-8")
    assert "no edit changed what came in" in failed(copy)


def test_an_agent_told_something_else_after_a_rejection_is_noticed(copy, monkeypatch):
    monkeypatch.setattr(checks, "NOT_APPROVED", "some other message")
    assert "the agent was told what was decided, and after a rejection nothing more" in failed(copy)


def test_a_reserved_number_in_the_payment_file_is_noticed(copy):
    payments = copy.payment_system().records()
    payments[0]["refund_id"] = "rp-reserved-x"
    copy.payments.write_text("".join(json.dumps(p) + "\n" for p in payments), encoding="utf-8")
    assert "no reserved ID, and no refund record twice" in failed(copy)
