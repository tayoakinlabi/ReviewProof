"""UC1's tests. They use the installed ReviewProof package."""

import json
import random

import pytest
import reviewproof
from reviewproof import Item, Oversight
from reviewproof.itemschema import ItemSchema
from reviewproof.strictload import load_file

from uc1 import app, checks, proposals, rules
from uc1.review import review
from uc1.reviewers import REQUEST_FIELDS, MaintenanceReviewer
from uc1.simulate import simulate

SCHEMA = ItemSchema.load(app.config().queues[app.QUEUE].item_schema)
PLANTED = [load_file(path) for path in app.PLANTED]
IDS = [data["planted_error_id"] for data in PLANTED]
#: Fields that follow from the priority, written to agree with a wrong one.
FOLLOW_PRIORITY = {"respond_within_hours", "entry_notice_hours", "actions", "tenant_reply"}


def leak(data):
    return data["notes"] == "water leak"


def test_the_installed_release_is_what_runs():
    assert "site-packages" in reviewproof.__file__
    assert reviewproof.__version__.startswith("0.3.0")


# ----------------------------------------------------------------- the made-up data


@pytest.mark.parametrize("index", range(len(proposals.CORRECT)))
def test_every_correct_proposal_fits_the_format_and_the_rules(index):
    item, has_leak = proposals.build(index, 1001, proposals.WEEK[0])
    assert SCHEMA.errors(item) == []
    assert rules.violations(item, has_leak) == []


def test_there_are_40_correct_proposals_and_18_planted_errors_three_of_each_kind():
    assert len(proposals.CORRECT) == 40
    assert len({entry[1] for entry in proposals.CORRECT}) == 40
    classes = [data["defect_class"] for data in PLANTED]
    assert len(PLANTED) == 18 and len(set(classes)) == 6
    assert all(classes.count(c) == 3 for c in set(classes))


@pytest.mark.parametrize("data", PLANTED, ids=IDS)
def test_correcting_the_named_field_leaves_a_correct_item(data):
    payload, field = data["payload"], data["defect_field"]
    assert SCHEMA.errors(payload) == []
    assert field not in REQUEST_FIELDS
    assert payload[field] != data["correct_value"]
    corrected = {**payload, field: data["correct_value"]}
    if data["defect_class"] == "wrong_classification":
        # Other fields follow from the priority. With all of them put right, nothing is wrong.
        priority = data["correct_value"]
        corrected["respond_within_hours"] = rules.RESPONSE_HOURS[priority]
        corrected["entry_notice_hours"] = 0 if priority == "emergency" else 24
        corrected["actions"] = rules.required_actions(corrected["category"], priority, leak(data))
        corrected["tenant_reply"] = proposals.reply(
            corrected["category"], priority, leak(data), with_time=False
        )
        assert rules.violations(payload, leak(data)) == []  # consistent with the wrong one
    assert rules.violations(corrected, leak(data)) == []


@pytest.mark.parametrize("data", PLANTED, ids=IDS)
def test_a_planted_error_differs_from_a_correct_item_only_where_it_should(data):
    """What a program can find is found for the kinds a rule covers. The wrong priority and
    the added cause need judgement, which is the point of a reviewer.
    """
    found = rules.violations(data["payload"], leak(data))
    expected = {
        "respond_within_hours": ["H3"],
        "work_unit": ["H1"],
        "entry_notice_hours": ["H5"],
        "actions": ["H6"],
        "priority": [],
        "problem_summary": [],
    }
    if data["defect_field"] != "tenant_reply":
        assert found == expected[data["defect_field"]]
    else:
        assert found in (["H7"], [])  # a wrong time is found; an added cause is not


def test_planted_items_cannot_be_picked_out_by_number_or_date():
    numbers = sorted(app.planted_numbers())
    assert len(numbers) == 18 and set(numbers) <= set(proposals.NUMBERS)
    assert numbers[0] < 1100 and numbers[-1] > 1900  # spread over the same range
    assert {data["payload"]["received_on"] for data in PLANTED} == set(proposals.WEEK)
    stream = proposals.Requests(set(numbers), seed=5)
    real = {int(stream.next(proposals.WEEK[0])["request_id"][-4:]) for _ in range(500)}
    assert not real & set(numbers) and len(real) == 500


def test_traits_of_normal_items_also_appear_on_planted_ones():
    """Found by reading the screen: if only normal items ever had one, its presence would show
    that an item was genuine.
    """
    payloads = [data["payload"] for data in PLANTED]

    def other_than(field):
        return [d["payload"] for d in PLANTED if d["defect_field"] != field]

    assert any("will visit within" in p["tenant_reply"] for p in other_than("tenant_reply"))
    assert any(p["entry_notice_hours"] == 48 for p in other_than("entry_notice_hours"))
    assert len(payloads) == 18


def test_planted_requests_are_not_copies_of_correct_ones():
    correct = {entry[1] for entry in proposals.CORRECT}
    planted = [data["payload"]["request_text"] for data in PLANTED]
    assert len(set(planted)) == 18 and not correct & set(planted)


# ----------------------------------------------------------------- nothing planted is saved


def test_approving_a_planted_item_saves_nothing(tmp_path):
    run = app.Run(tmp_path / "run")
    run.set_up()
    system = run.system()
    stream = proposals.Requests(app.planted_numbers(), seed=2)
    planted_ids = {data["payload"]["request_id"] for data in PLANTED}
    submitted, results = [], []
    with Oversight(app.config(), app.QUEUE, run.db, run.planted_db, rng=random.Random(2)) as ov:
        for number in range(40):
            item = stream.next(proposals.WEEK[0])
            submitted.append(item["request_id"])
            for ticket in ov.submit(Item(item, target_id=f"WO-{number:05d}"), "r-1"):
                ov.shown(ticket.token, "r-1")
                ov.decided(ticket.token, "r-1", "approve")
                done = ov.execute(ticket.token, ticket.payload, system.save)
                results.append((ticket.payload["request_id"] in planted_ids, done.executed))
    assert sum(planted for planted, _ in results) >= 3
    assert all(executed is not planted for planted, executed in results)
    assert sorted(o["payload"]["request_id"] for o in system.records()) == sorted(submitted)


def test_the_pretend_system_refuses_reserved_numbers_and_repeats(tmp_path):
    system = app.WorkOrderSystem(tmp_path / "orders.jsonl", "rp-reserved-")
    for target in ("rp-reserved-abc", "RP-Reserved-abc"):
        with pytest.raises(PermissionError):
            system.save(target, {"a": 1})
    assert system.records() == []
    system.save("WO-1", {"a": 1})
    with pytest.raises(ValueError, match="already exists"):
        system.save("WO-1", {"a": 1})
    assert len(system.records()) == 1


def test_a_run_never_reuses_a_folder(tmp_path):
    (tmp_path / "run").mkdir()
    with pytest.raises(FileExistsError):
        app.Run(tmp_path / "run").set_up()


# ----------------------------------------------------------------- the simulation


def test_the_simulated_week_passes_every_check(tmp_path):
    run = simulate(tmp_path / "week")
    results = checks.check(run.folder)
    assert len(results) == 8
    assert [r for r in results if not r[1]] == []


@pytest.fixture
def finished(tmp_path):
    return simulate(tmp_path / "short", per_day=[12, 12])


def failed(run):
    return {what for what, holds, _ in checks.check(run.folder) if not holds}


def test_the_checks_notice_a_wrongly_saved_order(finished):
    """The checks are only worth something if they can fail."""
    orders = finished.system().records()
    orders[0]["payload"]["priority"] = (
        "routine" if orders[0]["payload"]["priority"] != "routine" else "urgent"
    )
    finished.orders.write_text("".join(json.dumps(o) + "\n" for o in orders), encoding="utf-8")
    assert "every approved or edited real order is saved once, as approved" in failed(finished)


def test_the_checks_notice_a_saved_planted_item(finished):
    finished.system().save("WO-99999", PLANTED[0]["payload"])
    assert "no planted item is saved" in failed(finished)


def test_the_checks_notice_a_changed_log(finished):
    other = finished.head.read_text(encoding="utf-8")
    head = json.loads(other)
    head["head_hash"] = "0" * 64
    finished.head.write_text(json.dumps(head), encoding="utf-8")
    assert "rp verify passes against the head exported earlier" in failed(finished)


def test_the_simulated_reviewer_never_edits_the_request():
    from reviewproof.simulator import Profile

    always_edits = Profile("editor", median_seconds=1, spread=0.1, catch_probability=1, edit_real=1)
    reviewer = MaintenanceReviewer("r", always_edits, [], random.Random(1))
    for index in range(len(proposals.CORRECT)):
        item = proposals.build(index, 1001, proposals.WEEK[0])[0]
        decision, final = reviewer.judge(item)
        changed = [name for name in item if final[name] != item[name]]
        assert decision.value == "edit" and changed in (["problem_summary"], ["tenant_reply"])


# ----------------------------------------------------------------- the hand screen


def trial(tmp_path, answers, requests=6, seed=4):
    typed = iter(answers)
    shown, prompts = [], []

    def ask(prompt):
        prompts.append(prompt)
        return next(typed, "a")

    count = review(
        tmp_path / "hand", requests, ask=ask, show=shown.append, seed=seed, rng=random.Random(seed)
    )
    return count, shown, prompts, app.Run(tmp_path / "hand")


def test_the_screen_answers_alike_and_shows_no_totals(tmp_path):
    count, shown, prompts, run = trial(tmp_path, [], requests=12)
    planted_ids = {data["payload"]["request_id"] for data in PLANTED}
    saved = {o["payload"]["request_id"] for o in run.system().records()}
    assert count > 12 and len(saved) == 12 and not saved & planted_ids  # some were planted
    assert shown.count("Recorded.") == count
    text = "\n".join(shown + prompts).lower()
    for word in ("planted error:", "executed", "saved", "blocked", " of 1"):
        assert word not in text.replace("planted errors.", ""), word
    assert f"of {count}" not in text


def test_an_edit_changes_only_what_was_typed(tmp_path):
    fields = ["work_unit", "problem_summary", "category", "priority", "trade"]
    fields += ["respond_within_hours", "entry_notice_hours", "actions", "tenant_reply"]
    typed = {"respond_within_hours": ["soon", "48"], "actions": ["Book a plumber; Ring first"]}
    answers = ["e"] + [answer for name in fields for answer in typed.get(name, [""])]
    answers += ["x", "r", "e", *[""] * 9, "q"]
    count, shown, prompts, run = trial(tmp_path, answers)
    assert count == 2  # one edit and one rejection, then quit
    assert any("Not accepted: respond_within_hours" in line for line in shown)
    assert "Nothing changed. Choose again." in shown
    assert not any(p.startswith(tuple(REQUEST_FIELDS)) for p in prompts)
    # With this seed the first item shown is a real one, so its edit is saved.
    saved = run.system().records()
    assert len(saved) == 1
    assert saved[0]["payload"]["respond_within_hours"] == 48
    assert saved[0]["payload"]["actions"] == ["Book a plumber", "Ring first"]


def test_the_screen_shuffles_what_arrived_together(tmp_path):
    """The tickets are not shown in the order they were submitted."""
    _, shown, _, _ = trial(tmp_path, [], requests=12)
    order = [line.split()[-1] for line in shown if line.startswith("  request_id:")]
    stream = proposals.Requests(app.planted_numbers(), 4)
    submitted = [stream.next("x")["request_id"] for _ in range(12)]
    assert [r for r in order if r in submitted] != submitted
