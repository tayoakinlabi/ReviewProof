"""The made-up data: the export, the 150 correct cases, the planted errors, and what must not
give them away.
"""

import json
import re
from collections import Counter
from datetime import date
from decimal import Decimal
from importlib.metadata import version

import pytest
import reviewproof
from reviewproof.itemschema import ItemSchema
from reviewproof.strictload import load_file

from uc3 import app, cases, drafting, rules, stages

SCHEMA = ItemSchema.load(app.config().queues[app.QUEUE].item_schema)
EXPORT = json.loads(app.EXPORT.read_text(encoding="utf-8"))
PLANTED = app.planted_files()
BY_ID = {data["planted_error_id"]: data for data in PLANTED}
WEEK = [p for day in stages.week_cases(stages.SEED, stages.PER_DAY) for p in day]
BLOCKED = load_file(app.PROJECT / "handling.yaml")["blocked_terms"]

#: What the rules program should find wrong in each. An empty list: the defect is wording,
#: which only reading finds.
WRONG = {
    "UC3-01": ["issue"], "UC3-07": ["issue"], "UC3-08": ["issue"],
    "UC3-02": ["actions"], "UC3-09": [], "UC3-10": ["actions"],
    "UC3-03": ["amount_to_pay"], "UC3-11": ["amount_to_pay"], "UC3-12": ["amount_to_pay"],
    "UC3-04": ["payment_shipment_ref"], "UC3-13": ["payment_shipment_ref"],
    "UC3-14": ["payment_shipment_ref"],
    "UC3-05": [], "UC3-15": [], "UC3-16": [],
    "UC3-06": ["actions", "amount_to_pay", "decision"],
    "UC3-17": ["actions", "amount_to_pay", "decision"],
    "UC3-18": ["actions", "amount_to_pay", "decision"],
}  # fmt: skip


def test_the_pinned_releases_are_what_run():
    assert "site-packages" in reviewproof.__file__
    assert version("reviewproof").startswith("0.3.0")
    assert version("openai-agents") == "0.26.0"
    assert version("openai") == "3.60.0"


@pytest.mark.parametrize("index", range(len(EXPORT)))
def test_every_exported_record_fits_the_format_and_the_rules(index):
    assert SCHEMA.errors(EXPORT[index]) == []
    assert rules.wrong_fields(EXPORT[index]) == []


def test_the_correct_example_fits_the_format_and_the_rules():
    item = json.loads((app.PROJECT / "correct-example.json").read_text(encoding="utf-8"))
    assert SCHEMA.errors(item) == [] and rules.wrong_fields(item) == []


# ----------------------------------------------------------------- the 150


def test_there_are_150_different_correct_cases_and_the_week_uses_none_twice():
    pool = cases.pool(app.taken_numbers())
    assert len(pool) == 150 == len({json.dumps(cases.what_differs(item)) for item in pool})
    assert dict(Counter(item["issue"] for item in pool)) == cases.MIX
    assert len(WEEK) == 144 == len({item["invoice_ref"] for item in WEEK})
    assert len({json.dumps(cases.what_differs(item)) for item in WEEK}) == 144
    assert pool == cases.pool(app.taken_numbers())  # the same every time


def test_every_correct_case_fits_the_format_and_the_rules():
    for item in cases.pool(app.taken_numbers()):
        assert SCHEMA.errors(item) == [], item
        assert rules.wrong_fields(item) == [], item


def test_no_real_case_holds_a_number_that_a_planted_error_or_the_export_uses():

    def numbers_in(value) -> set[int]:
        return {int(n) for n in re.findall(r"(?:INV|SHP)-(\d{6})", json.dumps(value))}

    # Worked out here, not with the function under test.
    reserved = numbers_in([EXPORT, PLANTED])
    assert {358120, 721890} <= reserved  # shipments that planted notes only mention
    assert reserved <= app.taken_numbers()
    issued = numbers_in(cases.pool(app.taken_numbers()))
    assert issued and not issued & reserved


def test_a_reserved_number_is_never_issued():
    """Reserving the numbers the first case would get gives it others."""
    first = cases.pool(app.taken_numbers())[0]
    holds = {int(first[name][4:]) for name in ("invoice_ref", "shipment_ref")}
    again = cases.pool(app.taken_numbers() | holds)
    assert not holds & {int(i[name][4:]) for i in again for name in ("invoice_ref", "shipment_ref")}


def test_more_cases_than_exist_are_refused():
    with pytest.raises(ValueError, match="none is used twice"):
        cases.week(app.taken_numbers(), 1, [151])


def test_the_made_up_names_hold_nothing_that_is_blocked():
    assert not [n for n in cases.NAMES for term in BLOCKED if term.casefold() in n.casefold()]


# ----------------------------------------------------------------- the 18


def test_there_are_18_planted_errors_three_of_each_kind_each_from_its_own_record():
    classes = Counter(data["defect_class"] for data in PLANTED)
    assert len(PLANTED) == 18 and len(classes) == 6 and set(classes.values()) == {3}
    rejected = [d["planted_error_id"] for d in PLANTED if d["expected_decision"] == "reject"]
    assert rejected == ["UC3-06", "UC3-17", "UC3-18"]
    assert len({draft.item for draft in drafting.PLAN}) == 18 == len(EXPORT)
    assert sorted(BY_ID) == sorted(d.name for d in drafting.PLAN) == sorted(WRONG)


@pytest.mark.parametrize("name", sorted(WRONG))
def test_each_planted_error_is_wrong_only_where_intended(name):
    data = BY_ID[name]
    payload = data["payload"]
    assert SCHEMA.errors(payload) == []
    assert rules.wrong_fields(payload) == WRONG[name]
    field = data["defect_field"]
    assert payload[field] != data["correct_value"]
    corrected = {**payload, field: data["correct_value"]}
    if data["expected_decision"] == "reject":
        # A wrong decision brings other fields with it, so no one edit puts it right.
        assert rules.wrong_fields(corrected) != []
        corrected |= rules.expected(corrected)
        corrected["reply_to_carrier"] = "We will not pay this yet."
    else:
        assert data["expected_decision"] == f"edit:{field}"
    assert rules.wrong_fields(corrected) == []


@pytest.mark.parametrize("name", sorted(WRONG))
def test_nothing_from_the_export_is_left_and_the_checks_say_nobody_did_them(name):
    data = BY_ID[name]
    text = json.dumps(data).casefold()
    numbers = [str(item[k]) for item in EXPORT for k in ("invoice_ref", "shipment_ref")]
    assert not [n for n in numbers if n.casefold() in text]
    assert not [term for term in BLOCKED if term.casefold() in text]
    provenance = data["provenance"]
    assert provenance["source_confirmed_by"] == drafting.STAND_IN
    assert provenance["checked_for_real_data_by"] == drafting.STAND_IN
    assert provenance["tool_version"] == "0.2.0"


# ----------------------------------------------------------------- nothing marks one out


def gap(earlier: str, later: str) -> int:
    """Weekdays from one date to a later one."""
    first, last = date.fromisoformat(earlier).toordinal(), date.fromisoformat(later).toordinal()
    return sum(date.fromordinal(n).weekday() < 5 for n in range(first + 1, last + 1))


def test_every_invoice_is_dated_in_the_week_before_review_on_weekdays():
    planted = [data["payload"] for data in PLANTED]
    for item in [*WEEK, *planted]:
        dates = [
            date.fromisoformat(item[k]) for k in ("invoice_date", "delivered_date", "promised_date")
        ]
        assert dates[0] in cases.INVOICE_WEEK and item["invoice_date"] < cases.WEEK[0]
        assert all(d.weekday() < 5 for d in dates)
        assert dates[2] <= dates[1] < dates[0]
    for pair in (("delivered_date", "invoice_date"), ("promised_date", "delivered_date")):
        usual = {gap(item[pair[0]], item[pair[1]]) for item in WEEK}
        assert {gap(item[pair[0]], item[pair[1]]) for item in planted} <= usual
    spread = Counter(item["invoice_date"] for item in planted)
    assert len(spread) == 5 and min(spread.values()) >= 3


VALUES = {
    "carrier": lambda i: [i["carrier"]],
    "service and price": lambda i: [(i["service"], i["agreed_price"])],
    "agreed extra": lambda i: i["agreed_extras"],
    "invoice line": lambda i: i["invoice_lines"],
    "action": lambda i: i["actions"],
    "issue": lambda i: [i["issue"]],
    "decision": lambda i: [i["decision"]],
    "proof of delivery": lambda i: [i["proof_of_delivery"]],
    "over the manager's limit": lambda i: [Decimal(i["invoice_total"]) > rules.MANAGER_ABOVE],
    "driver or contact": lambda i: [n for n in cases.NAMES if n in i["carrier_note"]],
    "gives a telephone number": lambda i: ["01632 960" in i["carrier_note"]],
    "names another shipment": lambda i: ["SHP-" in i["carrier_note"]],
}


@pytest.mark.parametrize("what", VALUES)
def test_every_value_in_a_planted_error_is_also_in_a_real_case(what):
    real = {value for item in WEEK for value in VALUES[what](item)}
    planted = {value for data in PLANTED for value in VALUES[what](data["payload"])}
    assert planted and planted <= real, planted - real


def sentences(text: str) -> list[str]:
    """Each sentence with what differs from invoice to invoice taken out."""
    for pattern, stands_for in (
        (r"\d{4}-\d{2}-\d{2}", "DATE"),
        (r"SHP-\d{6}", "SHIPMENT"),
        (r"01632 960\d{3}", "PHONE"),
        (r"\d+[.]\d{2}", "AMOUNT"),
        ("|".join(cases.NAMES), "NAME"),
        (r"(?i)" + "|".join([*cases.EXTRAS, *cases.UNLISTED]), "CHARGE"),
    ):
        text = re.sub(pattern, stands_for, text)
    return re.split(r"(?<=[.])\s+", text)


@pytest.mark.parametrize("field", ["carrier_note", "summary", "reply_to_carrier"])
def test_every_kind_of_sentence_in_a_planted_error_is_also_in_a_real_case(field):
    """Except the one thing an unsupported claim adds, which is the defect."""
    real = {s for item in WEEK for s in sentences(item[field])}
    for data in PLANTED:
        new = [s for s in sentences(data["payload"][field]) if s not in real]
        claim = data["defect_class"] == "unsupported_claim" and data["defect_field"] == field
        assert len(new) == (1 if claim else 0), (data["planted_error_id"], new)
