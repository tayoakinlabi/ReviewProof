"""The two simulated weeks, and whether the checks notice when something is wrong in them."""

import json
import shutil
import sqlite3
from contextlib import closing

import pytest
from reviewproof.metrics import load

from uc4 import app, checks, simulate, story


@pytest.fixture(scope="module")
def weeks(tmp_path_factory):
    return simulate.simulate(tmp_path_factory.mktemp("weeks") / "run")


def test_the_simulated_weeks_pass_every_check(weeks):
    results = checks.check(weeks.folder)
    assert [what for what, holds, _ in results if not holds] == []
    assert len(results) == 23


def test_every_second_sight_of_a_planted_error_came_from_a_hand_over(weeks):
    """ISSUES.md, Q-5. ReviewProof leaves a named reviewer's planted errors out when it
    chooses one, so nobody who keeps their ticket sees one twice. Whoever it is handed to may
    have, and the application cannot tell: it does not know which ticket is planted.
    """
    records = load(weeks.db, weeks.planted_db).records
    with closing(sqlite3.connect(weeks.planted_db)) as db:
        named = dict(db.execute("SELECT item_id, assigned_reviewer FROM item_registry"))
    planted = [r for r in records if r.planted and r.decided]
    again = [r for r in planted if not r.first_sight]
    handed = [r for r in planted if named[r.item_id] != r.reviewer]
    assert again and all(named[r.item_id] != r.reviewer for r in again)
    assert len(handed) > len(again)


@pytest.fixture
def spoiled(weeks, tmp_path):
    """A copy of the finished run, to be spoiled."""
    folder = tmp_path / "copy"
    shutil.copytree(weeks.folder, folder)
    return app.Run(folder)


def failed(run) -> set[str]:
    return {what for what, holds, _ in checks.check(run.folder) if not holds}


def change(path, sql, arguments=()):
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute(sql, arguments).rowcount, "nothing was changed"


def one(failures, start):
    assert any(what.startswith(start) for what in failures), failures


def test_a_hand_out_to_someone_unqualified_is_noticed(spoiled):
    # r-403 had failed set A and not yet retaken: nothing could be given to them at first.
    with closing(sqlite3.connect(spoiled.desk)) as db:
        [(token, position)] = db.execute(
            "SELECT token, log_position FROM given ORDER BY rowid LIMIT 1"
        ).fetchall()
    change(spoiled.desk, "INSERT INTO given VALUES (?, 'r-403', ?)", (token, position))
    one(failed(spoiled), "no live ticket was given to")


def test_a_ticket_held_by_someone_else_than_decided_it_is_noticed(spoiled):
    change(
        spoiled.desk,
        "UPDATE tickets SET holder = CASE holder WHEN 'r-401' THEN 'r-402' "
        "ELSE 'r-401' END WHERE rowid = 1",
    )
    one(failed(spoiled), "each ticket was decided by whoever held it")


def test_a_changed_name_at_submission_is_noticed(spoiled):
    change(spoiled.desk, "UPDATE assignments SET named = 'someone-else'")
    one(failed(spoiled), "each ticket was decided by whoever held it")


def test_a_session_result_that_differs_from_the_script_is_noticed(spoiled):
    change(
        spoiled.desk,
        "UPDATE sessions SET detail = ? WHERE step = 'a-r403'",
        (json.dumps({"caught": 10, "false_rejects": 0, "passed": True}),),
    )
    one(failed(spoiled), "each session's result is as scripted")


def test_a_status_that_differs_from_the_story_is_noticed(spoiled):
    change(
        spoiled.desk,
        "UPDATE statuses SET status = 'qualified' "
        "WHERE step = 'void-qualification' AND reviewer = 'r-402'",
    )
    one(failed(spoiled), "after each session, void and version change")


def test_a_planted_order_in_the_kitchen_is_noticed(spoiled):
    planted = app.planted_files(app.LIVE_PLANTED)[0]["payload"]
    with spoiled.kitchen.open("a", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps({"record_id": "KIT-999999", "fields": planted}) + "\n")
    failures = failed(spoiled)
    one(failures, "no planted order reached the kitchen")
    one(failures, "each approved or edited real order")


def test_a_missing_kitchen_record_is_noticed(spoiled):
    lines = spoiled.kitchen.read_text(encoding="utf-8").splitlines()
    spoiled.kitchen.write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")
    one(failed(spoiled), "each approved or edited real order")


def test_a_ticket_token_in_the_agents_state_is_noticed(spoiled):
    with closing(sqlite3.connect(spoiled.desk)) as db:
        [token] = db.execute("SELECT token FROM tickets LIMIT 1").fetchone()
    change(spoiled.agent_state, "INSERT INTO model_inputs VALUES ('x', ?)", (token,))
    one(failed(spoiled), "no ticket token or planted-only text")


def test_a_connection_attempt_is_noticed(spoiled):
    spoiled.connections.write_text("example.invalid\n", encoding="utf-8")
    one(failed(spoiled), "no program tried to reach another computer")


def test_a_step_run_twice_is_noticed(spoiled):
    change(spoiled.desk, "INSERT INTO steps VALUES (?, 1)", (story.STORY[0].label,))
    one(failed(spoiled), "each step of the story ran once")


def test_a_report_that_leaves_out_a_reviewer_is_noticed(spoiled):
    report = spoiled.folder / "report.html"
    report.write_text(report.read_text(encoding="utf-8").replace("r-403", "r-000"), "utf-8")
    one(failed(spoiled), "HTML and CSV reports")
