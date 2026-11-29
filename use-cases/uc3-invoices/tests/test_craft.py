"""``rp craft``: it remakes the planted errors, what it refuses, what its messages hold,
and what changed after release 0.2.0 (ISSUES.md).
"""

import json
import re

import pytest
import yaml
from reviewproof.strictload import load_file

from uc3 import app, drafting

EXPORT = json.loads(app.EXPORT.read_text(encoding="utf-8"))
BLOCKED = load_file(app.PROJECT / "handling.yaml")["blocked_terms"]


def values_that_must_not_be_printed() -> set[str]:
    """What the export holds that is about a record or a person: numbers, dates, amounts,
    names and the wording.
    """
    found = set(BLOCKED)
    for item in EXPORT:
        for name in (
            "invoice_ref",
            "shipment_ref",
            "invoice_date",
            "promised_date",
            "delivered_date",
            "carrier_note",
            "summary",
            "reply_to_carrier",
        ):
            found.add(item[name])
        found.add(item["invoice_total"])
        found |= set(re.findall(r"01632 960\d{3}|\S+@\S+", item["carrier_note"]))
    return found


def assert_repeats_nothing(printed: str):
    assert printed
    repeated = [v for v in values_that_must_not_be_printed() if v.casefold() in printed.casefold()]
    assert not repeated, repeated


@pytest.fixture(scope="module")
def remade(tmp_path_factory):
    return drafting.make_all(tmp_path_factory.mktemp("craft") / "planted")


def without_time(path):
    """A planted error without what each remaking changes: when, and by which release.
    The committed files were drafted with 0.2.0.
    """
    data = load_file(path)
    del data["provenance"]["drafted_at"], data["provenance"]["tool_version"]
    return data


def test_the_recipe_remakes_all_18_planted_errors(remade):
    assert len(remade) == 18
    for path in app.PLANTED:
        assert without_time(remade[path.stem].path) == without_time(path), path.stem


def test_check_lists_the_changes_each_draft_intends(remade):
    for draft in drafting.PLAN:
        intended = {draft.field, *draft.reword}
        listed = set(remade[draft.name].changed)
        # A reworded value that comes out as it was is not a change.
        assert draft.field in listed and listed <= intended, (draft.name, listed, intended)


def test_check_stops_what_it_should_before_rewording(remade):
    """UC3-04 and UC3-13 have notes that name another exported record's shipment."""
    for name, other in (("UC3-04", 4), ("UC3-13", 5)):
        stopped = " ".join(remade[name].stopped_before)
        assert f"a value of 'shipment_ref' from export item {other} appears" in stopped
    assert "blocked term" in " ".join(remade["UC3-01"].stopped_before)


def test_no_message_repeats_a_value_from_the_export(remade):
    assert_repeats_nothing(" ".join(result.printed for result in remade.values()))


def test_working_files_are_not_kept(remade):
    folder = remade["UC3-01"].path.parent
    assert sorted(p.name for p in folder.iterdir()) == sorted(p.name for p in app.PLANTED)


# ----------------------------------------------------------------- what it refuses


class Draft:
    """A draft that could be finished, ready to be spoiled."""

    def __init__(self, folder, craft=None):
        self.craft = craft or drafting.Craft()
        self.work = folder / "work.yaml"
        self.out = folder / "finished.yaml"
        self.craft.start(4, "TRY-1", ("INV-111111", "SHP-222222"), self.work)
        drafting.edit_working(
            self.work,
            payload={"carrier_note": "No remarks.", "summary": "Something nothing supports."},
            defect_class="unsupported_claim",
            defect_field="summary",
            expected_decision="edit:summary",
        )

    def finish(self, checker="someone-else", acknowledge=True, craft=None):
        _, printed = self.craft("check", "--work", self.work)
        codes = drafting.warning_codes(printed) if acknowledge else []
        return (craft or self.craft)(
            "finish",
            "--work",
            self.work,
            "--source-confirmed-by",
            checker,
            "--checked-for-real-data-by",
            checker,
            "--out",
            self.out,
            *[part for code in codes for part in ("--acknowledge", code)],
        )


def refused(draft, outcome, message):
    status, printed = outcome
    assert status == 2 and message in printed, printed
    assert not draft.out.exists()
    assert_repeats_nothing(printed)


@pytest.fixture
def draft(tmp_path):
    return Draft(tmp_path)


def test_the_draft_the_refusals_start_from_can_be_finished(draft):
    status, printed = draft.finish()
    assert status == 0 and draft.out.exists(), printed


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        (
            "carrier_note",
            "See " + EXPORT[5]["shipment_ref"] + ".",
            "a value of 'shipment_ref' from export item 5 appears",
        ),
        ("carrier_note", "Signed at the " + BLOCKED[0] + " gate.", "blocked term number 1"),
        ("agreed_price", "970.00", "that would be a second defect"),
        ("payment_shipment_ref", "SHP-333333", "that would be a second defect"),
    ],
    ids=["another record's number", "a blocked name", "a second change", "a second wrong target"],
)
def test_check_and_finish_refuse(draft, field, value, message):
    drafting.edit_working(draft.work, payload={field: value})
    status, printed = draft.craft("check", "--work", draft.work)
    assert status == 2 and message in printed, printed
    assert_repeats_nothing(printed)
    refused(draft, draft.finish(), message)


def test_finish_refuses_an_unread_warning(draft):
    refused(draft, draft.finish(acknowledge=False), "acknowledge it with --acknowledge CODE")


def test_finish_refuses_the_author_as_a_checker(draft):
    refused(draft, draft.finish(checker=drafting.AUTHOR), "someone other than the author")


def test_finish_refuses_another_export(draft, tmp_path):
    changed = [dict(item) for item in EXPORT]
    changed[0]["carrier_note"] = "Changed."
    other = tmp_path / "other.json"
    other.write_text(json.dumps(changed), encoding="utf-8")
    refused(
        draft,
        draft.finish(craft=drafting.Craft(export=other)),
        "not the export the working file was started from",
    )


def test_without_set_the_profiles_patterns_make_new_numbers(tmp_path):
    work = tmp_path / "work.yaml"
    drafting.Craft().start(0, "TRY-2", None, work)
    payload = yaml.safe_load(work.read_text(encoding="utf-8"))["payload"]
    assert re.fullmatch(r"INV-\d{6}", payload["invoice_ref"])
    assert re.fullmatch(r"SHP-\d{6}", payload["shipment_ref"])
    assert payload["payment_shipment_ref"] == payload["shipment_ref"]  # keep copies the new one
    assert payload["shipment_ref"] != EXPORT[0]["shipment_ref"]


# ----------------------------------------------------------------- where it misleads (ISSUES.md)


def profile_with(tmp_path, old, new):
    text = (app.PROJECT / "handling.yaml").read_text(encoding="utf-8")
    changed, count = re.subn(old, new, text, flags=re.MULTILINE)
    assert count == 1
    path = tmp_path / "profile.yaml"
    path.write_text(changed, encoding="utf-8")
    return drafting.Craft(profile=path)


def both_replaced(tmp_path):
    return profile_with(
        tmp_path,
        r"^  payment_shipment_ref: .*$",
        '  payment_shipment_ref: {handling: replace, pattern: "SHP-{6 digits}"}',
    )


def test_i1_fixed_both_copies_of_one_number_get_one_new_value(tmp_path):
    draft = Draft(tmp_path, both_replaced(tmp_path))
    payload = yaml.safe_load(draft.work.read_text(encoding="utf-8"))["payload"]
    assert payload["shipment_ref"] == payload["payment_shipment_ref"] == "SHP-222222"
    status, printed = draft.finish()
    assert status == 0, printed


def test_i1_fixed_two_values_for_the_one_number_are_refused(tmp_path):
    craft = both_replaced(tmp_path)
    out = tmp_path / "work.yaml"
    status, printed = craft(
        "start",
        "--item",
        4,
        "--id",
        "TRY-1",
        "--author",
        drafting.AUTHOR,
        "--set",
        "invoice_ref=INV-111111",
        "--set",
        "shipment_ref=SHP-222222",
        "--set",
        "payment_shipment_ref=SHP-333333",
        "--shift-days",
        craft.dates_for(4),
        "--out",
        out,
    )
    assert status == 2 and "hold the same identifier" in printed, printed
    assert not out.exists()
    assert_repeats_nothing(printed)


def flipped(tmp_path, craft=None, note=None):
    """Record 6 with only its classification changed."""
    craft = craft or drafting.Craft()
    work, out = tmp_path / "w.yaml", tmp_path / "w2.yaml"
    craft.start(6, "TRY-3", ("INV-111111", "SHP-222222"), work)
    craft.run(
        "defect",
        "--work",
        work,
        "--mutator",
        "classification-flip",
        "--field",
        "issue",
        "--to",
        "charge_not_on_booking",
        "--out",
        out,
    )
    if note:
        drafting.edit_working(out, payload={"carrier_note": note})
    return craft.run("check", "--work", out)


WARNING = "the classification changed, and these read as before:"


def explanation(printed):
    [line] = [line for line in printed.splitlines() if WARNING in line]
    return line


def test_i2_the_explanation_warning_is_given_when_nothing_else_changed(tmp_path):
    assert "'carrier_note'" in explanation(flipped(tmp_path))


def test_i2_fixed_another_wording_change_does_not_silence_it(tmp_path):
    line = explanation(flipped(tmp_path, note="Slot met."))
    assert "'carrier_note'" not in line and "'summary'" in line


def test_i2_fixed_it_is_given_when_the_classification_is_a_review_field(tmp_path):
    craft = profile_with(tmp_path, r"^  issue: keep.*$", "  issue: review")
    line = explanation(flipped(tmp_path, craft))
    assert "'summary'" in line and "'issue'" not in line


def test_i3_a_wrong_decision_needs_the_fields_that_follow_from_it_to_be_review(tmp_path):
    craft = profile_with(tmp_path, r"^  amount_to_pay: review$", "  amount_to_pay: keep")
    work = tmp_path / "work.yaml"
    craft.start(5, "TRY-4", ("INV-111111", "SHP-222222"), work)
    drafting.edit_working(
        work,
        payload={"decision": "pay_in_full", "amount_to_pay": "640.00"},
        defect_class="policy_breach",
        defect_field="decision",
        expected_decision="reject",
    )
    status, printed = craft("check", "--work", work)
    assert status == 2 and "'amount_to_pay' is handled as keep" in printed
