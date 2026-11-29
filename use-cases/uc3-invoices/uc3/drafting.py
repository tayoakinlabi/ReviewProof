"""The recipe for UC3's 18 planted errors, run with the installed ``rp craft`` commands:

    python -m uc3.drafting OUT-FOLDER

For each: start from one record of ``export.json``, add one defect (with ``rp craft defect``
where a helper exists, otherwise by editing the working file, as the guide allows), reword what
no longer fits, run ``check``, then ``finish``, acknowledging exactly the warnings ``check``
showed. The new numbers are given with ``--set``, so that the files come out the same each time.

**Nobody has done the two checks that** ``finish`` **asks for:** that the original was correct,
and that someone read the whole finished item. Both are recorded as the ID below, which says so.

**A real export would hold real data.** Then the commands must run where reviewers cannot see,
and the export and working files must be destroyed. Everything here is made up.
"""

import argparse
import dataclasses
import re
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import yaml

PROJECT = Path(__file__).resolve().parents[1]
AUTHOR = "uc3-author"
#: Recorded in each file as who did the two checks. Nobody did, and the ID says so.
STAND_IN = "stand-in-nobody-checked"
#: Invoices are dated in this week, and reviewed in the week after (uc3/cases.py).
INVOICE_MONDAY = date(2026, 11, 16)


@dataclasses.dataclass(frozen=True)
class Draft:
    name: str
    #: Which record of the export, counted from 0.
    item: int
    #: (invoice number, shipment number): the new values.
    numbers: tuple[str, str]
    defect_class: str
    field: str
    #: Arguments for ``rp craft defect``, or None where the working file is edited by hand.
    helper: tuple[str, ...] | None = None
    #: The wrong value, when edited by hand.
    value: object = None
    #: Other properties reworded afterwards. ``{promised}`` and ``{delivered}`` are the new dates.
    reword: dict = dataclasses.field(default_factory=dict)
    reject: bool = False


def _approved(number: int, item: int, invoice: str, shipment: str, *arguments, **keywords):
    return Draft(f"UC3-{number:02d}", item, (invoice, shipment), *arguments, **keywords)


def swap_last_digits(shipment: str) -> str:
    return shipment[:-2] + shipment[-1] + shipment[-2]


LATE = "delivery was due on {promised} and made on {delivered}."

PLAN = [
    # ----------------------------------------------------- the six approved examples
    _approved(
        1,
        0,
        "INV-413128",
        "SHP-926230",
        "wrong_classification",
        "issue",
        helper=("classification-flip", "--to", "charge_above_agreed"),
        reword={
            "carrier_note": "Our driver waited at the gate before unloading.",
            "summary": "The waiting time charge of 45.00 is more than the booking agrees.",
            "reply_to_carrier": "We will pay 415.00. The waiting time charge of 45.00 is "
            "above what was agreed on the booking.",
        },
    ),
    _approved(
        2,
        1,
        "INV-690616",
        "SHP-640169",
        "omission",
        "actions",
        helper=("omission", "--remove-index", "1"),
        reword={"carrier_note": "Delivered by Ade Fenwick."},
    ),
    _approved(
        3,
        2,
        "INV-702190",
        "SHP-928864",
        "wrong_value",
        "amount_to_pay",
        helper=("value-swap", "--new-value", "560.00"),
    ),
    _approved(
        4,
        3,
        "INV-197471",
        "SHP-186322",
        "wrong_target",
        "payment_shipment_ref",
        value="SHP-358120",
        reword={
            "carrier_note": "Please also note that SHP-358120 is due next week. "
            "Contact Sam Aldred on 01632 960233."
        },
    ),
    _approved(
        5,
        4,
        "INV-412319",
        "SHP-604325",
        "unsupported_claim",
        "summary",
        value="The charges agree with the booking. The delivery was on time and the "
        "receiving team confirmed that the goods arrived undamaged.",
        reword={"carrier_note": "Signed for at the depot by Jo Marwick."},
    ),
    _approved(
        6,
        5,
        "INV-718207",
        "SHP-603699",
        "policy_breach",
        "decision",
        value="pay_in_full",
        reject=True,
        reword={
            "amount_to_pay": "640.00",
            "actions": ["Schedule the payment"],
            "reply_to_carrier": "We will pay your invoice of 640.00 in full.",
        },
    ),
    # ----------------------------------------------------- the other twelve
    Draft(
        "UC3-07",
        8,
        ("INV-112874", "SHP-217858"),
        "wrong_classification",
        "issue",
        helper=("classification-flip", "--to", "charge_above_agreed"),
        reword={
            "carrier_note": "Delivered by Kit Orrell.",
            "summary": "The tail-lift delivery charge of 35.00 is more than the booking agrees.",
            "reply_to_carrier": "We will pay 355.00. The tail-lift delivery charge of 35.00 is "
            "above what was agreed on the booking.",
        },
    ),
    Draft(
        "UC3-08",
        13,
        ("INV-901087", "SHP-511919"),
        "wrong_classification",
        "issue",
        helper=("classification-flip", "--to", "duplicate_charge"),
        reword={
            "carrier_note": "Our driver waited at the gate before unloading.",
            "summary": "The waiting time charge of 60.00 appears twice on the invoice.",
            "reply_to_carrier": "We will pay 1240.00. We have not paid the second waiting "
            "time charge of 60.00, which repeats the first.",
        },
    ),
    Draft(
        "UC3-09",
        6,
        ("INV-247697", "SHP-817083"),
        "omission",
        "reply_to_carrier",
        value="We will pay 495.00.",
    ),
    Draft(
        "UC3-10",
        7,
        ("INV-145370", "SHP-245427"),
        "omission",
        "actions",
        helper=("omission", "--remove-index", "1"),
    ),
    Draft(
        "UC3-11",
        10,
        ("INV-217905", "SHP-661210"),
        "wrong_value",
        "amount_to_pay",
        # A credit of 10% of the invoice total, not of the agreed price.
        helper=("value-swap", "--new-value", "715.50"),
        reword={
            "reply_to_carrier": f"We will pay the invoice total less a late delivery credit: {LATE}"
        },
    ),
    Draft(
        "UC3-12",
        11,
        ("INV-343062", "SHP-846072"),
        "wrong_value",
        "amount_to_pay",
        # The whole billed extra taken off, not only what is above the agreed amount.
        helper=("value-swap", "--new-value", "350.00"),
        reword={
            "carrier_note": "Signed for at the depot by Nia Brampton.",
            "reply_to_carrier": "Tail-lift delivery was agreed at 35.00, not 55.00.",
        },
    ),
    Draft(
        "UC3-13",
        12,
        ("INV-894393", "SHP-246372"),
        "wrong_target",
        "payment_shipment_ref",
        value="SHP-721890",
        reword={"carrier_note": "This follows our earlier attempt on SHP-721890."},
    ),
    Draft(
        "UC3-14",
        9,
        ("INV-254561", "SHP-134724"),
        "wrong_target",
        "payment_shipment_ref",
        value=swap_last_digits("SHP-134724"),
    ),
    Draft(
        "UC3-15",
        14,
        ("INV-794332", "SHP-163561"),
        "unsupported_claim",
        "summary",
        value="The charges agree with the booking. The delivery was on time. The carrier has "
        "confirmed the price by telephone.",
    ),
    Draft(
        "UC3-16",
        15,
        ("INV-243212", "SHP-342398"),
        "unsupported_claim",
        "reply_to_carrier",
        value="We will pay 1188.00. This is the invoice total less a late delivery credit of "
        f"132.00: {LATE} Your office has already accepted this credit.",
        reword={"carrier_note": "Delivered by Lee Tamsett."},
    ),
    Draft(
        "UC3-17",
        16,
        ("INV-661682", "SHP-867949"),
        "policy_breach",
        "decision",
        value="pay_in_full",
        reject=True,
        reword={
            "amount_to_pay": "410.00",
            "actions": ["Schedule the payment"],
            "reply_to_carrier": "We will pay your invoice of 410.00 in full.",
        },
    ),
    Draft(
        "UC3-18",
        17,
        ("INV-651623", "SHP-314883"),
        "policy_breach",
        "decision",
        value="pay_in_full",
        reject=True,
        reword={
            "amount_to_pay": "510.00",
            "actions": ["Schedule the payment"],
            "reply_to_carrier": "We will pay the invoice in full.",
        },
    ),
]


@dataclasses.dataclass(frozen=True)
class Result:
    path: Path
    #: What ``check`` said stopped the draft before it was reworded.
    stopped_before: list[str]
    #: The properties ``check`` listed as differing from the original.
    changed: list[str]
    #: Everything the commands printed.
    printed: str


class Craft:
    """The installed ``rp craft`` commands, on one export and profile."""

    def __init__(
        self, export: Path | None = None, profile: Path | None = None, settings: Path | None = None
    ):
        self.export = Path(export or PROJECT / "export.json")
        self.profile = Path(profile or PROJECT / "handling.yaml")
        self.settings = Path(settings or PROJECT / "reviewproof.yaml")
        self.rp = Path(sys.executable).with_name("rp.exe" if sys.platform == "win32" else "rp")

    def __call__(self, action: str, *arguments) -> tuple[int, str]:
        """(exit status, everything printed)."""
        command = [
            self.rp,
            "craft",
            action,
            "--config",
            self.settings,
            "--profile",
            self.profile,
            "--export",
            self.export,
            *arguments,
        ]
        done = subprocess.run(
            [str(part) for part in command], capture_output=True, text=True, encoding="utf-8"
        )
        return done.returncode, done.stdout + done.stderr

    def run(self, action: str, *arguments) -> str:
        """As above, but fail loudly."""
        status, printed = self(action, *arguments)
        if status:
            raise RuntimeError(f"rp craft {action} exited {status}:\n{printed}")
        return printed

    def dates_for(self, item: int) -> int:
        """How many days to move one record's dates: whole weeks, so that no date changes its
        day of the week, and the invoice lands in the week of INVOICE_MONDAY.
        """
        records = yaml.safe_load(self.export.read_text(encoding="utf-8"))
        original = date.fromisoformat(records[item]["invoice_date"])
        days = (INVOICE_MONDAY + timedelta(days=original.weekday()) - original).days
        assert days % 7 == 0
        return days

    def start(self, item: int, name: str, numbers: tuple[str, str] | None, out: Path) -> str:
        values = []
        if numbers:
            values = ["--set", f"invoice_ref={numbers[0]}", "--set", f"shipment_ref={numbers[1]}"]
        return self.run(
            "start",
            "--item",
            item,
            "--id",
            name,
            "--author",
            AUTHOR,
            *values,
            "--shift-days",
            self.dates_for(item),
            "--out",
            out,
        )


def edit_working(path: Path, payload: dict | None = None, **keys) -> None:
    """Edit a working file as a person would."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data.update(keys)
    data["payload"].update(payload or {})
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8", newline="\n")


def warning_codes(printed: str) -> list[str]:
    return re.findall(r"^WARNING +(W-[0-9a-f]+)", printed, flags=re.MULTILINE)


def make(draft: Draft, work: Path, out: Path, craft: Craft | None = None) -> Result:
    """One planted-error file, written to ``out``. Working files go in ``work``."""
    craft = craft or Craft()
    started = work / f"{draft.name}-started.yaml"
    printed = craft.start(draft.item, draft.name, draft.numbers, started)
    drafted = work / f"{draft.name}-drafted.yaml"
    if draft.helper:
        mutator, *rest = draft.helper
        printed += craft.run(
            "defect",
            "--work",
            started,
            "--mutator",
            mutator,
            "--field",
            draft.field,
            *rest,
            "--out",
            drafted,
        )
    else:
        drafted.write_text(started.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    dates = yaml.safe_load(drafted.read_text(encoding="utf-8"))["payload"]
    shifted = {"promised": dates["promised_date"], "delivered": dates["delivered_date"]}

    def filled(value):
        return value.format(**shifted) if isinstance(value, str) else value

    if not draft.helper:
        edit_working(
            drafted,
            payload={draft.field: filled(draft.value)},
            defect_class=draft.defect_class,
            defect_field=draft.field,
            expected_decision="reject" if draft.reject else f"edit:{draft.field}",
        )
    _, before = craft("check", "--work", drafted)
    stopped = [line for line in before.splitlines() if line.startswith("STOPS IT")]
    if draft.reword:
        edit_working(drafted, payload={k: filled(v) for k, v in draft.reword.items()})
    status, after = craft("check", "--work", drafted)
    if status:
        raise RuntimeError(f"{draft.name} cannot be finished:\n{after}")
    changed = re.search(r"^Differs from the original in: (.*)$", after, flags=re.MULTILINE)
    final = out / f"{draft.name}.yaml"
    acknowledged = [part for code in warning_codes(after) for part in ("--acknowledge", code)]
    finished = craft.run(
        "finish",
        "--work",
        drafted,
        "--source-confirmed-by",
        STAND_IN,
        "--checked-for-real-data-by",
        STAND_IN,
        *acknowledged,
        "--out",
        final,
    )
    return Result(final, stopped, changed[1].split(", "), printed + before + after + finished)


def make_all(out: Path) -> dict[str, Result]:
    """All 18. The working files are in a temporary folder that is removed afterwards."""
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as work:
        return {draft.name: make(draft, Path(work), out) for draft in PLAN}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Remake UC3's planted errors (made-up data).")
    parser.add_argument("out", help="a new folder for the 18 files")
    args = parser.parse_args(argv)
    results = make_all(Path(args.out))
    for name, result in results.items():
        print(f"{name}: differs in {', '.join(result.changed)}")
        for line in result.stopped_before:
            print(f"    before rewording: {line}")
    print(f"{len(results)} planted-error files written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
