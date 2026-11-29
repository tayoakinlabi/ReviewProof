"""A whole simulated week, run once, and proof that the checks on it can fail."""

import json
import shutil

import pytest

from uc3 import app, checks
from uc3.agent import Store
from uc3.desk import REVIEWERS, Desk
from uc3.simulate import simulate


@pytest.fixture(scope="module")
def week(tmp_path_factory):
    return simulate(tmp_path_factory.mktemp("uc3") / "week").folder


@pytest.fixture
def copy(week, tmp_path):
    shutil.copytree(week, tmp_path / "copy")
    return app.Run(tmp_path / "copy")


def failed(run):
    return {what for what, holds, _ in checks.check(run.folder) if not holds}


ONCE = "each approved or edited real payment posted once, as decided; no rejected one"
LEAK = "no ticket token or planted-only text in the agent's saved state or model input"


def test_the_simulated_week_passes_every_check(week):
    results = checks.check(week)
    assert len(results) == 15
    assert [r for r in results if not r[1]] == []


def rewrite(run, payments):
    run.payments.write_text("".join(json.dumps(p) + "\n" for p in payments), encoding="utf-8")


def test_a_payment_made_differently_from_the_decision_is_noticed(copy):
    payments = copy.finance_system().records()
    payments[0]["fields"]["amount_to_pay"] = "1.00"
    rewrite(copy, payments)
    assert ONCE in failed(copy)


def test_a_missing_payment_is_noticed(copy):
    rewrite(copy, copy.finance_system().records()[1:])
    assert ONCE in failed(copy)


def test_a_planted_payment_is_noticed(copy):
    copy.finance_system().post_payment("PAY-999999", **app.planted_files()[0]["payload"])
    assert "no planted payment is posted" in failed(copy)


def test_a_reserved_number_in_the_finance_file_is_noticed(copy):
    payments = copy.finance_system().records()
    payments[0]["record_id"] = "rp-reserved-x"
    rewrite(copy, payments)
    assert "no reserved ID, and no payment record twice" in failed(copy)


def test_a_run_not_ended_or_resumed_twice_is_noticed(copy):
    Desk(copy.desk).query(
        "UPDATE runs SET resumed = 2 WHERE run_id = (SELECT run_id FROM runs LIMIT 1)"
    )
    assert "every paused run ended, resumed once" in failed(copy)


def test_a_missing_stage_is_noticed(copy):
    Desk(copy.desk).query("DELETE FROM stages WHERE name = 'resume' AND day = 4")
    assert "intake, review and resume each ran as their own program" in failed(copy)


def decisions(copy):
    return [json.loads(n) for n in copy.decisions.read_text(encoding="utf-8").splitlines()]


def write_decisions(copy, notes):
    copy.decisions.write_text("".join(json.dumps(n) + "\n" for n in notes), encoding="utf-8")


def test_a_week_without_a_real_rejection_is_noticed(copy):
    planted = {d["payload"]["invoice_ref"] for d in app.planted_files()}
    notes = decisions(copy)
    for note in notes:
        if note["decision"] == "reject" and note["shown"]["invoice_ref"] not in planted:
            note["decision"] = "approve"
    write_decisions(copy, notes)
    assert "real payments approved, edited and rejected, and planted errors rejected" in failed(
        copy
    )


def test_a_proposal_used_twice_is_noticed(copy):
    planted = {d["payload"]["invoice_ref"] for d in app.planted_files()}
    notes = decisions(copy)
    real = [n for n in notes if n["shown"]["invoice_ref"] not in planted]
    repeated = {**real[0]["shown"], "invoice_ref": real[1]["shown"]["invoice_ref"]}
    real[1]["shown"] = repeated
    write_decisions(copy, notes)
    assert "no correct proposal is used twice" in failed(copy)


def test_an_edit_to_the_record_is_noticed(copy):
    notes = decisions(copy)
    note = next(n for n in notes if n["decision"] == "edit")
    note["final"]["carrier_note"] += " changed"
    write_decisions(copy, notes)
    assert "no edit changed the record" in failed(copy)


@pytest.mark.parametrize("which", ["a real item", "a planted item"])
def test_a_decision_by_the_wrong_reviewer_is_noticed(copy, which):
    planted = {d["payload"]["invoice_ref"] for d in app.planted_files()}
    notes = decisions(copy)
    note = next(
        n for n in notes if (n["shown"]["invoice_ref"] in planted) == (which == "a planted item")
    )
    note["reviewer"] = next(r for r in REVIEWERS if r != note["reviewer"])
    write_decisions(copy, notes)
    assert "each ticket was decided by the reviewer it was meant for" in failed(copy)


def test_a_report_that_leaves_out_a_reviewer_is_noticed(copy):
    report = copy.folder / "report.csv"
    report.write_text(
        report.read_text(encoding="utf-8").replace(REVIEWERS[1], "someone"), encoding="utf-8"
    )
    assert "HTML and CSV reports with individual results" in failed(copy)


@pytest.mark.parametrize("what", ["a ticket token", "a planted invoice number"])
@pytest.mark.parametrize("where", ["the model's input", "a file beside the saved state"])
def test_something_planted_in_the_agents_data_is_noticed(copy, what, where):
    if what == "a ticket token":
        [(secret,)] = Desk(copy.desk).query("SELECT token FROM tickets LIMIT 1")
    else:
        secret = app.planted_files()[0]["payload"]["invoice_ref"]
    if where == "the model's input":
        Store(copy.agent_state).query(
            "INSERT INTO model_inputs VALUES ('x', ?)", (json.dumps([{"content": secret}]),)
        )
    else:
        # As SQLite's own journal files are.
        (copy.folder / "agent.sqlite-copy").write_bytes(b"\x00" + secret.encode() + b"\x00")
    assert LEAK in failed(copy)


def test_a_model_told_something_else_after_a_rejection_is_noticed(copy, monkeypatch):
    monkeypatch.setattr(checks, "NOT_APPROVED", "some other message")
    assert "the model was told what was decided, and after a rejection nothing more" in failed(copy)


def test_an_attempt_to_reach_another_computer_is_noticed(copy):
    copy.connections.write_text("api.openai.com\n", encoding="utf-8")
    assert "no program tried to reach another computer" in failed(copy)


def test_a_changed_head_is_noticed(copy):
    head = json.loads(copy.head.read_text(encoding="utf-8"))
    head["head_hash"] = "0" * 64
    copy.head.write_text(json.dumps(head), encoding="utf-8")
    assert "rp verify passes against the head exported earlier" in failed(copy)


def test_a_missing_report_is_noticed(copy):
    (copy.folder / "report.csv").unlink()
    assert "HTML and CSV reports with individual results" in failed(copy)


def test_a_planted_error_that_lost_its_approval_is_noticed(copy):
    app.rp(
        "plant",
        "retire",
        "--config",
        app.SETTINGS,
        "--planted",
        copy.planted_db,
        "--by",
        "uc3-approver",
        "--reason",
        "a test",
        "UC3-01",
    )
    assert "18 planted errors imported and approved" in failed(copy)
