"""The AI system version on record, and who it lets count as qualified (ADR-013)."""

import dataclasses
import json

import pytest
import yaml
from deploy import DEMO, QUEUE, item
from qual_support import is_correct, load_pool, plan, sit

from reviewproof import Item, Oversight, OversightError
from reviewproof.cli.main import main
from reviewproof.models import QualificationStatus
from reviewproof.store import StoreError

SYSTEM = "deviation-classifier"
QUALIFIED = QualificationStatus.QUALIFIED
LAPSED = QualificationStatus.REQUALIFICATION_REQUIRED
NOT = QualificationStatus.NOT_QUALIFIED


class Versions:
    """A deployment, and processes whose settings name different prompt versions."""

    def __init__(self, deployment):
        self.d = deployment
        text = (DEMO / "reviewproof.yaml").read_text(encoding="utf-8")
        assert text.count('prompt_version: "1"') == 1
        for version in ("1", "2", "22"):
            changed = text.replace('prompt_version: "1"', f'prompt_version: "{version}"')
            (deployment.folder / f"v{version}.yaml").write_text(changed, encoding="utf-8")

    def config(self, version):
        context = dataclasses.replace(self.d.config.systems[SYSTEM], prompt_version=version)
        return dataclasses.replace(self.d.config, systems={SYSTEM: context})

    def open(self, version, seed=1):
        """A process with these settings, left open until the test ends."""
        return self.d.open(seed=seed, config=self.config(version))

    def settings(self, version):
        """The command line's options for settings naming ``version``."""
        return [
            "--config", str(self.d.folder / f"v{version}.yaml"),
            "--db", str(self.d.db), "--planted", str(self.d.planted_db),
        ]  # fmt: skip

    def on_record(self):
        [row] = self.d.query(
            "SELECT s.prompt_version AS v FROM queues q "
            "JOIN systems s ON s.system_id = q.system_id WHERE q.queue_id = 'deviation-triage'"
        )
        return row["v"]

    def changes(self):
        rows = self.d.query(
            "SELECT data FROM events WHERE type = 'context_registered' ORDER BY event_id"
        )
        return [json.loads(row["data"])["prompt_version"] for row in rows]

    def label(self, system_id):
        [row] = self.d.query(f"SELECT prompt_version FROM systems WHERE system_id = '{system_id}'")
        return row["prompt_version"]


@pytest.fixture
def versions(make):
    return Versions(make())


def passes(ov, reviewer, ids):
    """One whole session: every defect rejected, and no correct item."""
    sessions = ov.qualification()
    session = sessions.start(reviewer, plan(ids))
    return sit(sessions, session)


def state(ov, reviewer):
    return ov.qualification().status(reviewer).status


# ----------------------------------------------------------------- what records a change


def _library_actions():
    def keyed_review(ov, world):
        for ticket in world["tickets"]:
            ov.shown(ticket.token, "r-1")
            ov.decided(ticket.token, "r-1", "approve")
            ov.settle(ticket.token, ticket.payload)
        ov.execute_call("call-1", item(0).payload, lambda *a: None)

    def replay(ov, world):
        again = ov.submit(item(0), "r-1", key="call-1")
        assert {t.token for t in again} == {t.token for t in world["tickets"]}

    def void(ov, world):
        voids = ov.voids()
        voids.request(world["used"], "qa-8", "not_defective", "Invented.", "QR-1")
        voids.confirm(world["used"], "qa-9")

    def session(ov, world):
        sessions = ov.qualification()
        assert sessions.finish(world["session"].session_id)

    def answers(ov, world):
        sessions = ov.qualification()
        for ticket in world["session"].items:
            sessions.judged(ticket.token, "r-5", {"classification": "minor"})
            sessions.shown(ticket.token, "r-5")
            sessions.answered(ticket.token, "r-5", "reject")

    return {
        "opening and nothing else": lambda ov, world: None,
        "gate_status": lambda ov, world: ov.gate_status(),
        "the planted library": lambda ov, world: ov.planted.all(),
        "feedback": lambda ov, world: ov.feedback("r-1", batch=True),
        "call_status": lambda ov, world: ov.call_status("call-1"),
        "showing, deciding, settling and executing": keyed_review,
        "repeating a keyed submission": replay,
        "voiding": void,
        "qualification status": lambda ov, world: ov.qualification().status("r-1"),
        "answering a session": answers,
        "abandoning a session": lambda ov, world: ov.qualification().abandon(
            world["session"].session_id
        ),
    }


def history(versions):
    """Work done under prompt 1 and then 2, which is on record: a paused keyed call proposed
    under 2, a planted error with results, and a session started under 2.
    """
    first = versions.open("1")
    load_pool(first, range(40))
    load_pool(first, range(40, 52), purpose="live")
    ov = versions.open("2", seed=3)
    ov.register_system()
    used = None
    for number in range(1, 20):
        tickets = ov.submit(item(number))
        if len(tickets) == 2:
            rows = versions.d.query(
                "SELECT planted_error_id AS p FROM item_registry WHERE kind = 'planted'",
                planted=True,
            )
            used = rows[0]["p"]
            break
    tickets = ov.submit(item(0), "r-1", key="call-1")
    session = ov.qualification().start("r-5", plan([f"Q-{n:03d}" for n in range(10)]))
    assert versions.on_record() == "2" and used
    return {"tickets": tickets, "used": used, "session": session}


@pytest.mark.req("REQ-030")
@pytest.mark.parametrize("settings", ["1", "22"], ids=["an earlier version", "one never used"])
@pytest.mark.parametrize("action", _library_actions())
def test_only_a_new_submission_or_a_registration_records_a_change(versions, action, settings):
    world = history(versions)
    before = versions.changes()
    other = versions.open(settings)
    _library_actions()[action](other, world)
    assert versions.changes() == before and versions.on_record() == "2"
    assert versions.d.verify().ok


@pytest.mark.req("REQ-030")
@pytest.mark.parametrize("settings", ["1", "22"], ids=["an earlier version", "one never used"])
@pytest.mark.parametrize(
    ("command", "status", "said"),
    [
        (["qualify", "status", "--queue", QUEUE, "--reviewer", "r-1"], 2, "cannot say"),
        (
            ["plant", "void", "{used}", "--by", "qa-8", "--reason", "not_defective",
             "--explanation", "Invented.", "--reference", "QR-1"],
            0, "void requested",
        ),
        (["qualify", "abandon", "--queue", QUEUE, "{session}"], 0, "ABANDONED"),
        (["plant", "list"], 0, "Q-000"),
        (["report", "--out", "{out}"], 0, "report.html"),
        (["verify"], 0, "Chain intact"),
    ],
    ids=["qualify status", "plant void", "qualify abandon", "plant list", "report", "verify"],
)  # fmt: skip
def test_no_command_but_register_records_a_change(
    versions, command, status, said, settings, capsys
):
    world = history(versions)
    before = versions.changes()
    values = {
        "used": world["used"],
        "session": world["session"].session_id,
        "out": str(versions.d.folder / "report.html"),
    }
    arguments = [part.format(**values) for part in command]
    options = versions.settings(settings)
    if arguments[0] == "verify":
        options = options[2:]
    capsys.readouterr()
    found = main([*arguments, *options])
    captured = capsys.readouterr()
    assert (found, said in captured.out + captured.err) == (status, True), captured
    assert versions.changes() == before and versions.on_record() == "2"


@pytest.mark.req("REQ-030")
def test_the_first_opening_records_the_first_version_and_later_ones_nothing(versions):
    versions.open("1")
    versions.open("2")
    versions.open("22")
    assert versions.changes() == ["1"] and versions.on_record() == "1"


@pytest.mark.req("REQ-030")
def test_each_queues_first_version_is_logged_even_one_another_queue_has(versions):
    versions.open("1")
    base = versions.config("1")
    queue = base.queues[QUEUE]
    both = dataclasses.replace(
        base, queues={QUEUE: queue, "second": dataclasses.replace(queue, name="second")}
    )
    Oversight(both, "second", versions.d.db, versions.d.planted_db).close()
    rows = versions.d.query(
        "SELECT queue_id FROM events WHERE type = 'context_registered' ORDER BY event_id"
    )
    assert [r["queue_id"] for r in rows] == [QUEUE, "second"]
    assert versions.d.query("SELECT * FROM reviewers") == []


@pytest.mark.req("REQ-030")
def test_a_submission_under_other_settings_records_the_change_once_with_the_item(versions, caplog):
    versions.open("1")
    changed = versions.open("2")
    changed.submit(item(1))
    changed.submit(item(2))
    assert versions.changes() == ["1", "2"]
    assert "an earlier version" not in caplog.text
    rows = versions.d.query("SELECT type, system_id FROM events ORDER BY event_id")
    assert [r["type"] for r in rows[1:3]] == ["context_registered", "submitted"]
    assert {versions.label(r["system_id"]) for r in rows[1:]} == {"2"}


def test_a_submission_that_fails_records_nothing(versions, monkeypatch):
    versions.open("1")
    changed = versions.open("2")

    def broken(*arguments, **keywords):
        raise StoreError("made to fail after the version was recorded")

    monkeypatch.setattr(changed, "_write", broken)
    with pytest.raises(StoreError):
        changed.submit(item(1))
    assert versions.changes() == ["1"] and versions.on_record() == "1"
    monkeypatch.undo()
    changed.submit(item(1))
    assert versions.changes() == ["1", "2"] and versions.d.verify().ok


# ----------------------------------------------------------------- processes left open


@pytest.mark.req("REQ-030", "REQ-034")
def test_a_process_left_open_records_its_return_and_the_new_passes_lapse(versions, caplog):
    """ADR-013, case 1b. Release 0.2.0 recorded nothing, and the pass went on counting."""
    old = versions.open("1")
    ids = load_pool(old, range(12))
    new = versions.open("2")
    new.register_system()
    assert passes(new, "r-2", ids[:10]).passed and state(new, "r-2") is QUALIFIED
    old.submit(item(3), "r-2")
    assert versions.changes() == ["1", "2", "1"]
    assert "an earlier version of the AI system" in caplog.text
    assert state(new, "r-2") is LAPSED and state(old, "r-2") is LAPSED
    new.submit(item(4))  # and the current process records its own again
    assert versions.changes() == ["1", "2", "1", "2"]
    assert state(new, "r-2") is LAPSED  # the pass is older than the latest change


@pytest.mark.req("REQ-031", "REQ-034")
def test_a_process_left_open_can_neither_start_a_session_nor_call_anyone_qualified(versions):
    """ADR-013, case 1c. Release 0.2.0 reported the reviewer as qualified."""
    old = versions.open("1")
    ids = load_pool(old, range(24))
    new = versions.open("2")
    new.register_system()
    before = len(versions.d.query("SELECT * FROM events"))
    with pytest.raises(OversightError, match="no session was started") as refused:
        old.qualification().start("r-3", plan(ids[:10]))
    assert "on record: model demo-model 1.0, prompt 2" in str(refused.value)
    assert "in your settings: model demo-model 1.0, prompt 1" in str(refused.value)
    assert len(versions.d.query("SELECT * FROM events")) == before
    assert versions.d.query("SELECT * FROM qualification_items", planted=True) == []

    assert passes(new, "r-3", ids[:10]).passed
    for process, differ, expected in ((old, True, LAPSED), (new, False, QUALIFIED)):
        found = process.qualification().status("r-3")
        assert (found.status, found.settings_differ) == (expected, differ)
    unknown = old.qualification().status("r-9")
    assert (unknown.status, unknown.settings_differ) == (NOT, True)


@pytest.mark.req("REQ-031", "REQ-034")
def test_settings_never_used_before_get_no_session_and_nobody_qualified(versions):
    ov = versions.open("1")
    ids = load_pool(ov, range(12))
    assert passes(ov, "r-1", ids[:10]).passed
    typo = versions.open("22")
    assert state(typo, "r-1") is LAPSED and state(ov, "r-1") is QUALIFIED
    with pytest.raises(OversightError, match="no session was started"):
        typo.qualification().start("r-1", plan(ids[2:12]))
    assert versions.changes() == ["1"]


@pytest.mark.req("REQ-031")
def test_a_session_keeps_its_version_whatever_settings_finish_it(versions):
    ov = versions.open("1")
    ids = load_pool(ov, range(12))
    new = versions.open("2")
    new.register_system()
    session = new.qualification().start("r-1", plan(ids[:10]))
    stale = versions.open("1", seed=5)
    sessions = stale.qualification()
    for ticket in session.items:
        sessions.judged(ticket.token, "r-1", {"classification": "minor"})
        sessions.shown(ticket.token, "r-1")
        sessions.answered(
            ticket.token, "r-1", "approve" if is_correct(ticket.payload) else "reject"
        )
    assert sessions.finish(session.session_id).passed
    rows = versions.d.query(
        "SELECT DISTINCT system_id FROM events WHERE type LIKE 'qualification%'"
    )
    assert [versions.label(r["system_id"]) for r in rows] == ["2"]
    assert state(new, "r-1") is QUALIFIED
    [row] = versions.d.query("SELECT qualification_status AS s FROM reviewers")
    assert row["s"] == "qualified"


def test_the_summary_column_is_not_set_for_a_pass_older_than_the_latest_change(versions):
    ov = versions.open("1")
    ids = load_pool(ov, range(12))
    session = ov.qualification().start("r-1", plan(ids[:10]))
    ov.register_system(prompt_version="2")
    ov.register_system(prompt_version="1")  # the session's version is on record again
    assert sit(ov.qualification(), session, catch=lambda p: True).passed
    [row] = versions.d.query("SELECT qualification_status AS s FROM reviewers")
    assert row["s"] != "qualified" and state(ov, "r-1") is not QUALIFIED


@pytest.mark.req("REQ-025")
def test_a_voids_entry_carries_the_version_on_record(versions):
    world = history(versions)
    stale = versions.open("1", seed=7)
    voids = stale.voids()
    voids.request(world["used"], "qa-8", "not_defective", "Invented.", "QR-1")
    voids.confirm(world["used"], "qa-9")
    [row] = versions.d.query("SELECT system_id FROM events WHERE type = 'planted_voided'")
    assert versions.label(row["system_id"]) == "2" and versions.d.verify().ok


# ----------------------------------------------------------------- registering


@pytest.mark.req("REQ-030")
@pytest.mark.parametrize(
    ("file_first", "values"),
    [(True, True), (True, False), (False, True)],
    ids=["file first, with a value", "file first, with none", "file after, with a value"],
)
def test_register_works_whether_the_file_is_updated_before_or_after(
    versions, capsys, file_first, values
):
    ov = versions.open("1")
    for ticket in ov.submit(item(1)):
        ov.shown(ticket.token, "r-7")
    arguments = ["system", "register", *versions.settings("2" if file_first else "1")]
    arguments += ["--queue", QUEUE, *(["--prompt-version", "2"] if values else [])]
    assert main(arguments) == 0
    out = capsys.readouterr().out
    assert "Recorded model demo-model 1.0, prompt 2" in out
    assert "1 reviewer(s) flagged" in out and "  r-7" in out
    assert ("Now update" in out) is not file_first
    assert versions.changes() == ["1", "2"]
    assert main(["system", "register", *versions.settings("2"), "--queue", QUEUE]) == 2
    assert "nothing that identifies" in capsys.readouterr().err


def test_register_system_with_no_values_records_what_the_settings_say(versions):
    versions.open("1")
    new = versions.open("2")
    assert new.register_system() == []
    assert versions.changes() == ["1", "2"]
    with pytest.raises(OversightError, match="nothing that identifies"):
        new.register_system()


def test_qualify_status_with_other_settings_says_so_and_cannot_answer(versions, capsys):
    ov = versions.open("1")
    ids = load_pool(ov, range(12))
    assert passes(ov, "r-1", ids[:10]).passed
    command = ["qualify", "status", "--queue", QUEUE, "--reviewer", "r-1"]
    assert main([*command, *versions.settings("1")]) == 0
    assert "r-1: qualified" in capsys.readouterr().out
    assert main([*command, *versions.settings("2")]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "on record: model demo-model 1.0, prompt 1, tools demo-tool-schema" in captured.err
    assert "in your settings: model demo-model 1.0, prompt 2" in captured.err
    assert "Nothing was recorded" in captured.err and "qualified" not in captured.err


def test_qualify_start_with_other_settings_writes_no_worksheet(versions, capsys):
    ov = versions.open("1")
    ids = load_pool(ov, range(12))
    plan_file = versions.d.folder / "plan.yaml"
    (versions.d.folder / "correct.json").write_text(
        json.dumps(list(plan(ids[:10]).correct_items)), encoding="utf-8"
    )
    plan_file.write_text(
        yaml.safe_dump(
            {
                "queue": QUEUE,
                "planted_errors": ids[:10],
                "correct_items": "correct.json",
                "pass": {"min_caught": 8, "max_false_rejects": 1},
            }
        ),
        encoding="utf-8",
    )
    sheet = versions.d.folder / "sheet.json"
    command = ["qualify", "start", "--queue", QUEUE, "--reviewer", "r-1"]
    command += ["--plan", str(plan_file), "--out", str(sheet)]
    assert main([*command, *versions.settings("2")]) == 2
    assert "no session was started" in capsys.readouterr().err
    assert not sheet.exists() and versions.changes() == ["1"]


# ----------------------------------------------------------------- the refusal (finding 4)

SECRETS = ("QMS-OTHER", "QMS-REC-0002", "r-alice", "r-bob", "Mockaril")


@pytest.mark.parametrize(
    ("differs", "named"),
    [
        (("target",), "the target."),
        (("content",), "the content."),
        (("reviewer",), "the reviewer."),
        (("target", "content"), "the target and content."),
        (("target", "content", "reviewer"), "the target, content and reviewer."),
    ],
)
def test_the_refusal_names_what_differs_and_no_value_or_name(deployment, ov, differs, named):
    first = item(2)
    ov.submit(first, "r-alice", key="k")
    payload = {**first.payload, "product": "Mockaril"} if "content" in differs else first.payload
    target = "QMS-OTHER" if "target" in differs else first.target_id
    reviewer = "r-bob" if "reviewer" in differs else "r-alice"
    with pytest.raises(OversightError) as refused:
        ov.submit(Item(payload=payload, target_id=target), reviewer, key="k")
    message = str(refused.value)
    assert f"what differs now is {named}" in message
    assert ("reviewer function must give the same name" in message) == ("reviewer" in differs)
    assert not any(secret in message for secret in SECRETS)
    # A planted item with the pair changes nothing about what is said.
    assert ov.submit(first, "r-alice", key="k")


def test_only_a_queues_own_earlier_version_is_called_a_return(versions, caplog):
    """Another queue's use of a version does not make it an earlier one for this queue."""

    def both(version):
        base = versions.config(version)
        queue = base.queues[QUEUE]
        queues = {QUEUE: queue, "second": dataclasses.replace(queue, name="second")}
        return dataclasses.replace(base, queues=queues)

    def opened(version, name):
        return Oversight(both(version), name, versions.d.db, versions.d.planted_db)

    opened("1", QUEUE).close()
    opened("2", "second").close()  # prompt 2 is on record for the second queue only
    with opened("2", QUEUE) as ov:
        ov.submit(item(1))  # new to this queue
    assert "an earlier version" not in caplog.text
    with opened("1", QUEUE) as ov:
        ov.submit(item(2))
    assert "an earlier version of the AI system behind queue 'deviation-triage'" in caplog.text


@pytest.mark.req("REQ-031")
def test_a_change_during_a_session_leaves_its_later_entries_under_its_version(versions):
    ov = versions.open("1")
    ids = load_pool(ov, range(12))
    session = ov.qualification().start("r-1", plan(ids[:10]))
    ov.register_system(prompt_version="2")
    sessions = ov.qualification()
    for ticket in session.items:
        sessions.judged(ticket.token, "r-1", {"classification": "minor"})
        sessions.shown(ticket.token, "r-1")
        sessions.answered(
            ticket.token, "r-1", "approve" if is_correct(ticket.payload) else "reject"
        )
    assert sessions.finish(session.session_id).passed
    rows = versions.d.query(
        "SELECT DISTINCT system_id FROM events WHERE type LIKE 'qualification%'"
    )
    assert [versions.label(r["system_id"]) for r in rows] == ["1"]
    assert versions.on_record() == "2" and state(ov, "r-1") is LAPSED
