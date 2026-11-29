"""The made-up data: correct cases, planted errors, and what must not give them away."""

from importlib.metadata import version

import pytest
import reviewproof
from reviewproof.itemschema import ItemSchema

from uc2 import app, cases, rules, stages
from uc2.reviewers import REQUEST_FIELDS

SCHEMA = ItemSchema.load(app.config().queues[app.QUEUE].item_schema)
PLANTED = app.planted_files()
IDS = [data["planted_error_id"] for data in PLANTED]


def wants(data):
    return data["notes"] == "asks for a replacement"


def test_the_pinned_releases_are_what_run():
    assert "site-packages" in reviewproof.__file__
    assert version("reviewproof").startswith("0.3.0")
    assert version("langgraph") == "1.2.24"
    assert version("langgraph-checkpoint-sqlite") == "3.1.3"


@pytest.mark.parametrize("index", range(len(cases.CORRECT)))
def test_every_correct_case_fits_the_format_and_the_rules(index):
    item, wants_exchange = cases.build(index, 1001, 300001, 300002, cases.WEEK[0])
    assert SCHEMA.errors(item) == []
    assert rules.violations(item, wants_exchange) == []
    assert "ORD-OLDER" not in item["customer_message"]


def test_there_are_40_correct_cases_and_18_planted_errors_three_of_each_kind():
    assert len(cases.CORRECT) == 40
    assert len({entry[7] for entry in cases.CORRECT}) == 40
    classes = [data["defect_class"] for data in PLANTED]
    assert len(PLANTED) == 18 and len(set(classes)) == 6
    assert all(classes.count(c) == 3 for c in set(classes))
    assert sum(data["expected_decision"] == "reject" for data in PLANTED) == 2


def put_right(data):
    """The planted payload with its defect corrected, and what follows from it."""
    payload, field = data["payload"], data["defect_field"]
    corrected = {**payload, field: data["correct_value"]}
    if field == "reason" or data["expected_decision"] == "reject":
        decision, amount = rules.outcome(
            corrected["reason"],
            corrected["days_since_delivery"],
            corrected["price_paid"],
            wants(data),
        )
        if field == "decision":
            assert decision == data["correct_value"]
        corrected.update(
            decision=decision,
            refund_amount=amount,
            actions=rules.required_actions(corrected["reason"], decision, amount),
            customer_reply=rules.reply(decision, amount),
        )
    return corrected


@pytest.mark.parametrize("data", PLANTED, ids=IDS)
def test_correcting_the_named_field_leaves_a_correct_case(data):
    payload, field = data["payload"], data["defect_field"]
    assert SCHEMA.errors(payload) == []
    assert field not in REQUEST_FIELDS
    assert payload[field] != data["correct_value"]
    assert rules.violations(put_right(data), wants(data)) == []


@pytest.mark.parametrize("data", PLANTED, ids=IDS)
def test_a_planted_error_breaks_only_what_it_should(data):
    """The wrong reason and the added claim need judgement, which is a reviewer's job."""
    found = rules.violations(data["payload"], wants(data))
    field, defect_class = data["defect_field"], data["defect_class"]
    if defect_class in ("wrong_classification", "unsupported_claim"):
        assert found == []  # consistent with itself
    elif field == "refund_order_id":
        assert found == ["R1"]
    elif field == "decision":  # a late request approved: the decision, and what follows
        assert "R4" in found
    elif field == "refund_amount":
        assert found in (["R4"], ["R4", "R5"])
    else:
        assert found in (["R5"], ["R6"])


def test_traits_of_normal_cases_also_appear_on_planted_ones():
    """A trait only normal cases had would show that an item was genuine, and the reverse."""

    def among(field):
        return [d["payload"] for d in PLANTED if d["defect_field"] != field]

    assert any(p["customer_reply"].endswith("your refund.") for p in among("customer_reply"))
    assert any(p["decision"] == "refuse" for p in among("decision"))
    assert any(p["decision"] == "exchange" for p in among("decision"))
    assert any(rules.MANAGER in p["actions"] for p in among("actions"))
    assert any("ORD-" in p["customer_message"] for p in among("refund_order_id"))
    correct = [
        cases.build(i, 1001, 300001, 300002, cases.WEEK[0])[0] for i in range(len(cases.CORRECT))
    ]
    assert any(i["customer_reply"].endswith("your refund.") for i in correct)
    assert any("ORD-" in i["customer_message"] for i in correct)
    assert any(rules.MANAGER in i["actions"] for i in correct)


def test_planted_cases_cannot_be_picked_out_by_number_date_or_wording():
    taken_cases, taken_orders = app.taken_numbers()
    assert len(taken_cases) == 18
    assert min(taken_cases) < 2000 and max(taken_cases) > 9000
    assert {d["payload"]["requested_on"] for d in PLANTED} == set(cases.WEEK)
    week = [item for day in stages.week_cases(5, [200]) for item in day]
    assert not {int(i["case_id"][-4:]) for i in week} & taken_cases
    assert not {int(i["order_id"][-6:]) for i in week} & taken_orders
    assert len({i["case_id"] for i in week}) == 200
    messages = {entry[7] for entry in cases.CORRECT}
    planted = [d["payload"]["customer_message"] for d in PLANTED]
    assert len(set(planted)) == 18 and not messages & set(planted)


def test_every_program_is_given_the_same_week():
    assert stages.week_cases(1, stages.PER_DAY) == stages.week_cases(1, stages.PER_DAY)
    assert [len(day) for day in stages.week_cases(1, stages.PER_DAY)] == stages.PER_DAY
    assert stages.week_cases(1, [3]) != stages.week_cases(2, [3])


def test_the_simulated_reviewer_never_edits_what_came_in():
    import random

    from reviewproof.simulator import Profile

    from uc2.reviewers import RefundReviewer

    always_edits = Profile("editor", median_seconds=1, spread=0.1, catch_probability=1, edit_real=1)
    reviewer = RefundReviewer("r", always_edits, [], random.Random(1))
    for index in range(len(cases.CORRECT)):
        item = cases.build(index, 1001, 300001, 300002, cases.WEEK[0])[0]
        decision, final = reviewer.judge(item)
        changed = [name for name in item if final[name] != item[name]]
        assert decision.value == "edit" and changed in (["summary"], ["customer_reply"])
