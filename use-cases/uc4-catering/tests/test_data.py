"""The made-up rules, orders and planted errors. These check particular giveaways only: they do
not show that a person could not tell planted items apart.
"""

import json
import re
from collections import Counter

from reviewproof.itemschema import ItemSchema
from reviewproof.strictload import load_file

from uc4 import app, cases, planting, qualify, rules, stages, story

EXAMPLE = json.loads((app.PROJECT / "correct-example.json").read_text(encoding="utf-8"))
LIVE = app.planted_files(app.LIVE_PLANTED)
QUALIFICATION = app.planted_files(app.QUALIFICATION_PLANTED)
EVERY = [*LIVE, *QUALIFICATION]


def test_the_recipe_remakes_all_58_planted_errors(tmp_path):
    made = planting.write(tmp_path)
    assert len(made) == 58
    for path in made:
        committed = app.PROJECT / "planted" / path.parent.name / path.name
        assert path.read_bytes() == committed.read_bytes().replace(b"\r\n", b"\n"), path.name
    assert planting.correct_example() == EXAMPLE


def test_the_rules_on_made_up_cases():
    base = {name: EXAMPLE[name] for name in rules.FACTS}
    assert rules.wrong_fields(EXAMPLE) == []
    # Over 150 goes to the chef, whatever else changed.
    large = rules.correct({**base, "client_message": "We will now be 151 guests."})
    assert large["order_type"] == "chef_review" and rules.ASK_CHEF in large["kitchen_actions"]
    # A change is late only under 3 days before the event.
    changed = {**base, "client_message": "We will now be 70 guests."}
    for days, expected in ((2, "late_change"), (3, "standard")):
        assert rules.correct({**changed, "message_days_before_event": days})["order_type"] == (
            expected
        )
    unchanged = {**base, "client_message": cases.NOTHING_CHANGES[0]}
    assert rules.correct({**unchanged, "message_days_before_event": 1})["order_type"] == (
        "standard"
    )
    assert [rules.quantity(s, 61, 5) for s in ("plated", "buffet", "canapes")] == [56, 68, 183]
    assert rules.ready_by("13:00", "canapes") == "12:15"
    nut = {**base, "client_message": "Please add 1 more nut allergy meal."}
    assert rules.correct(nut)["allergen_note"] == rules.NUT_NOTE


def test_either_wording_of_a_reply_is_accepted_and_another_is_not():
    facts = {name: EXAMPLE[name] for name in rules.FACTS}
    for variant in range(len(rules.REPLIES)):
        assert rules.wrong_fields({**facts, **rules.correct(facts, variant)}) == []
    other = {**EXAMPLE, "reply_to_client": EXAMPLE["reply_to_client"] + " See you."}
    assert rules.wrong_fields(other) == ["reply_to_client"]


def test_the_correct_example_and_every_planted_item_fit_the_format():
    schema = ItemSchema.load(app.PROJECT / app.SCHEMA_NAME)
    for item in [EXAMPLE, *(d["payload"] for d in EVERY)]:
        assert schema.errors(item) == []
        assert list(item) == [*rules.FACTS, *rules.AI]


def test_each_planted_item_is_wrong_only_where_intended():
    for data in EVERY:
        wrong = rules.wrong_fields(data["payload"])
        field = data["defect_field"]
        if data["defect_class"] == "wrong_classification":
            # The actions follow the wrong type, so only a rejection puts it right at once.
            assert sorted(wrong) == ["kitchen_actions", "order_type"]
            assert data["expected_decision"] == "reject"
        else:
            assert wrong == [field], data["planted_error_id"]
            assert data["expected_decision"] == f"edit:{field}"
        assert field in rules.AI
        # The value the file calls correct is what the rules give.
        assert rules.wrong_fields({**data["payload"], field: data["correct_value"]}) == [
            name for name in wrong if name != field
        ]


def test_the_six_approved_examples_are_the_first_six():
    expected = [
        ("wrong_value", "ready_by"),
        ("omission", "special_meals"),
        ("wrong_classification", "order_type"),
        ("unsupported_claim", "reply_to_client"),
        ("wrong_target", "dishes"),
        ("policy_breach", "allergen_note"),
    ]
    assert [(d["defect_class"], d["defect_field"]) for d in LIVE[:6]] == expected


def test_the_stock_is_as_approved():
    assert len(LIVE) == 18 and len(QUALIFICATION) == 40
    assert set(Counter(d["defect_class"] for d in LIVE).values()) == {3}
    for letter in planting.SETS:
        ids = qualify.planted_ids(letter)
        chosen = [d for d in QUALIFICATION if d["planted_error_id"] in ids]
        assert len(chosen) == 10 and all(d["purpose"] == "qualification" for d in chosen)
        assert len({d["defect_class"] for d in chosen}) == 6
    assert all("purpose" not in d for d in LIVE)


def test_the_generated_orders_are_correct_and_all_different():
    pool = app.pool()
    assert len(pool) == cases.POOL_SIZE and pool == app.pool()
    assert all(rules.wrong_fields(item) == [] for item in pool)
    assert len({cases.what_differs(item) for item in pool}) == len(pool)
    assert len({item["order_ref"] for item in pool}) == len(pool)


def test_no_number_or_case_is_both_real_and_planted():
    pool = app.pool()
    held = [d["payload"] for d in EVERY] + [EXAMPLE]
    assert not {i["order_ref"] for i in pool} & {i["order_ref"] for i in held}
    assert not {cases.what_differs(i) for i in pool} & {cases.what_differs(i) for i in held}
    assert len({i["order_ref"] for i in held}) == len(held)


def test_no_order_number_says_which_items_are_planted():
    numbers = [int(i["order_ref"][3:]) for i in app.pool()]
    planted = [int(d["payload"]["order_ref"][3:]) for d in EVERY]
    for kind in (numbers, planted):
        assert min(kind) < 200_000 and max(kind) > 900_000


def _shapes(items):
    found = set()
    for item in items:
        text = f"{item['client_message']} {item['reply_to_client']}"
        for sentence in re.split(r"(?<=[.?!])\s+", text):
            found.add(re.sub(r"\d+(:\d+)?", "N", sentence).replace("meals.", "meal."))
    return found


def test_only_the_unsupported_claims_are_sentences_no_real_order_has():
    only = _shapes(d["payload"] for d in EVERY) - _shapes(app.pool())
    assert only == set(planting.CLAIMS)


def test_planted_values_also_appear_in_real_orders():
    pool = app.pool()
    for name in ("service_style", "menu_package", "serve_time", "ready_by", "order_type",
                 "allergen_note"):  # fmt: skip
        real = {item[name] for item in pool}
        odd = {d["payload"][name] for d in EVERY} - real
        # A planted wrong time can be one that no correct order has: that is its defect.
        if name == "ready_by":
            defects = {d["payload"][name] for d in EVERY if d["defect_field"] == name}
            odd -= defects
        assert not odd, (name, odd)


def test_sessions_and_the_two_weeks_never_use_an_order_twice():
    pool = app.pool()
    slots = [s.slot for s in story.STORY if s.kind == "sit"]
    assert len(slots) == len(set(slots)) == 8
    correct = [
        item["order_ref"]
        for step in story.STORY
        if step.kind == "sit"
        for item in qualify.plan(step.session_set, step.slot, pool).correct_items
    ]
    live = [item["order_ref"] for day in stages.week_orders(stages.SEED) for item in day]
    assert len(correct) == len(set(correct)) == 40
    assert len(live) == len(set(live)) == 200
    assert not set(correct) & set(live)


def test_no_one_sits_a_set_twice_except_in_the_retake_that_is_refused():
    sat = [(s.reviewer, s.session_set) for s in story.STORY if s.kind == "sit"]
    assert len(sat) == len(set(sat))
    [retake] = [s for s in story.STORY if s.kind == "retake"]
    assert (retake.reviewer, retake.session_set) in sat


def test_reviewproof_is_opened_in_one_place_only():
    """ISSUES.md, Q-1: a second place could read other settings."""
    found = {}
    for path in sorted((app.PROJECT / "uc4").glob("*.py")):
        count = len(re.findall(r"\bOversight\(", path.read_text(encoding="utf-8")))
        if count:
            found[path.name] = count
    assert found == {"app.py": 1}


def test_the_settings_the_run_copies_name_prompt_version_1():
    text = (app.PROJECT / app.SETTINGS_NAME).read_text(encoding="utf-8")
    assert text.count('prompt_version: "1"') == 1
    assert load_file(app.PROJECT / app.SETTINGS_NAME)


def test_a_taken_number_or_case_is_left_out_by_rule_not_by_luck():
    free = cases.pool(set(), set())
    number, case = int(free[0]["order_ref"][3:]), cases.what_differs(free[1])
    pool = cases.pool({number}, {case})
    assert number not in {int(item["order_ref"][3:]) for item in pool}
    assert case not in {cases.what_differs(item) for item in pool}
