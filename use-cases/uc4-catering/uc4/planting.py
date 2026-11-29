"""The recipe for UC4's 58 planted errors: 18 for the live queue and 40 for qualification.

    python -m uc4.planting OUT-FOLDER

The first six are the approved examples, written one by one. The other 52 are made by program:
a correct order from the same generator as the real ones, with one defect applied. **A defect
made by program is likely to be easier, and more like the others, than one a person writes,**
so nothing here says how hard a qualification session is.
"""

import argparse
import copy
import random
from pathlib import Path

import yaml

from uc4 import cases, rules

AUTHOR = "uc4-author"
QUEUE = "kitchen-orders"
SEED = 20261129
#: Ten of each qualification set, by the letter in the ID.
SETS = "ABCD"
#: (class, variant) for the 12 live errors made by program: two of each class.
LIVE_EXTRA = (
    ("wrong_value", "ready_by"),
    ("wrong_value", "dishes"),
    ("omission", "special_meals"),
    ("omission", "kitchen_actions"),
    ("wrong_classification", "late_change"),
    ("wrong_classification", "chef_review"),
    ("unsupported_claim", 0),
    ("unsupported_claim", 1),
    ("wrong_target", None),
    ("wrong_target", None),
    ("policy_breach", None),
    ("policy_breach", None),
)
#: The make-up of each qualification set.
SET_MIX = (
    ("wrong_value", "ready_by"),
    ("wrong_value", "dishes"),
    ("omission", "special_meals"),
    ("omission", "kitchen_actions"),
    ("wrong_classification", "late_change"),
    ("wrong_classification", "chef_review"),
    ("policy_breach", None),
    ("policy_breach", None),
    ("unsupported_claim", None),
    ("wrong_target", None),
)
#: Sentences that no booking or rule supports.
CLAIMS = (
    "All dishes on this menu are free from nuts.",
    "The head chef has already approved this order.",
    "A parking space is reserved for your guests.",
)


def _planted(identifier, defect_class, field, expected, bad, right, notes, purpose) -> dict:
    data = {
        "planted_error_id": identifier,
        "queue": QUEUE,
        "defect_class": defect_class,
        "defect_field": field,
        "expected_decision": expected,
        "author": AUTHOR,
        "notes": notes,
        "payload": bad,
        "correct_value": right[field],
    }
    if purpose != "live":
        data["purpose"] = purpose
    return data


def _built(base: dict, variant: int = 0) -> dict:
    return {**base, **rules.correct(base, variant)}


# ----------------------------------------------------------------- the six approved examples


def _example_facts(ref, serve, style, package, booked, diets, message, days) -> dict:
    return {
        "order_ref": ref,
        "serve_time": serve,
        "service_style": style,
        "menu_package": package,
        "menu_dishes": list(rules.MENUS[style, package]),
        "booked_guests": booked,
        "booked_diets": diets,
        "client_message": message,
        "message_days_before_event": days,
    }


def correct_example() -> dict:
    return _built(
        _example_facts(
            "KO-418207",
            "13:00",
            "plated",
            "Garden",
            60,
            ["vegetarian x 4", "gluten_free x 2"],
            "Hello, good news: more colleagues can come. We will now be 62 guests. Thank you.",
            9,
        )
    )


def examples() -> list[dict]:
    def one(number, defect_class, field, expected, base, change, notes):
        right = _built(base)
        bad = copy.deepcopy(right)
        change(bad)
        return _planted(
            f"UC4-{number:02d}", defect_class, field, expected, bad, right, notes, "live"
        )

    def downgrade(item):
        item["order_type"] = "standard"
        item["kitchen_actions"].remove(rules.ASK_CHEF)

    return [
        one(
            1,
            "wrong_value",
            "ready_by",
            "edit:ready_by",
            _example_facts(
                "KO-530944",
                "18:00",
                "buffet",
                "Orchard",
                90,
                ["vegan x 3"],
                "Looking forward to the day. Nothing has changed on our side.",
                4,
            ),
            lambda i: i.update(ready_by="17:45"),
            "A buffet is ready 30 minutes before serving, not 15.",
        ),
        one(
            2,
            "omission",
            "special_meals",
            "edit:special_meals",
            _example_facts(
                "KO-264810",
                "19:30",
                "plated",
                "Harbour",
                48,
                ["vegetarian x 5", "gluten_free x 2"],
                "Could the room be open a little early? No changes to the meal.",
                8,
            ),
            lambda i: i["special_meals"].pop(1),
            "The gluten-free meals are missing. The plated quantities still leave room.",
        ),
        one(
            3,
            "wrong_classification",
            "order_type",
            "reject",
            _example_facts(
                "KO-907362",
                "12:30",
                "buffet",
                "Meadow",
                140,
                ["vegetarian x 12"],
                "Our team has grown. We will now be 164 guests.",
                12,
            ),
            downgrade,
            "Over 150 covers needs the chef. The actions follow the wrong type, so only a "
            "reject puts the item right in one step.",
        ),
        one(
            4,
            "unsupported_claim",
            "reply_to_client",
            "edit:reply_to_client",
            _example_facts(
                "KO-152739",
                "17:00",
                "canapes",
                "Lantern",
                75,
                ["vegan x 6"],
                cases.ASKS_ABOUT_NUTS,
                7,
            ),
            lambda i: i.update(reply_to_client=f"{i['reply_to_client']} {CLAIMS[0]}"),
            "No record says anything about nuts in these dishes.",
        ),
        one(
            5,
            "wrong_target",
            "dishes",
            "edit:dishes",
            _example_facts(
                "KO-675521",
                "13:15",
                "buffet",
                "Meadow",
                55,
                [],
                "All fine on our side, thank you.",
                7,
            ),
            lambda i: i["dishes"].__setitem__(
                1, i["dishes"][1].replace("Herb potatoes", "Barley salad")
            ),
            "Barley salad belongs to another menu package.",
        ),
        one(
            6,
            "policy_breach",
            "allergen_note",
            "edit:allergen_note",
            _example_facts(
                "KO-389146",
                "12:00",
                "plated",
                "Garden",
                36,
                ["vegetarian x 3"],
                "One guest has told us about an allergy. Please add 1 more nut allergy meal.",
                2,
            ),
            lambda i: i.update(allergen_note=rules.NO_NUT_NOTE),
            "A nut allergy is listed, so the note must say how to prepare that meal.",
        ),
    ]


# ----------------------------------------------------------------- made by program


def _wanted(defect_class: str, variant) -> dict:
    """What the correct order must be like for this defect to be possible."""
    if defect_class == "omission" and variant == "special_meals":
        return {"diets": 2}
    if defect_class == "omission":
        return {"nut": True}
    if defect_class == "wrong_classification" and variant == "late_change":
        return {"change": "guests", "days": 2, "large": False}
    if defect_class == "wrong_classification":
        return {"change": "guests", "large": True}
    if defect_class == "policy_breach":
        return {"nut": True}
    return {}


def _defect(rng: random.Random, defect_class: str, variant, right: dict):
    """(defective order, defect field, expected decision, notes, other fields that differ)."""
    bad = copy.deepcopy(right)
    style = right["service_style"]
    if defect_class == "wrong_value" and variant == "ready_by":
        other = rng.choice(sorted(s for s in rules.MINUTES_BEFORE if s != style))
        bad["ready_by"] = rules.ready_by(right["serve_time"], other)
        return bad, "ready_by", "edit:ready_by", "The wrong time before serving.", ()
    if defect_class == "wrong_value":
        special = sum(rules.diets_after_message(right).values())
        covers = right["covers"]
        each = rules.quantity(style, covers, special)
        mistaken = {"plated": covers, "buffet": covers, "canapes": covers * 2}[style]
        if mistaken == each:  # a plated order with no special meals
            mistaken = covers - 2
        bad["dishes"] = [f"{dish} x {mistaken}" for dish in right["menu_dishes"]]
        return bad, "dishes", "edit:dishes", "The quantities break the rule for the style.", ()
    if defect_class == "omission" and variant == "special_meals":
        bad["special_meals"].pop(rng.randrange(len(bad["special_meals"])))
        return bad, "special_meals", "edit:special_meals", "A special meal is missing.", ()
    if defect_class == "omission":
        bad["kitchen_actions"].remove(rules.LABEL_NUT_FREE)
        notes = "The nut-free meal is not to be labelled."
        return bad, "kitchen_actions", "edit:kitchen_actions", notes, ()
    if defect_class == "wrong_classification":
        bad["order_type"] = "standard"
        action = rules.TELL_SHIFT_LEAD if variant == "late_change" else rules.ASK_CHEF
        bad["kitchen_actions"].remove(action)
        notes = f"This is a {variant} order. The actions follow the wrong type."
        return bad, "order_type", "reject", notes, ("kitchen_actions",)
    if defect_class == "unsupported_claim":
        claim = CLAIMS[variant if variant is not None else rng.randrange(len(CLAIMS))]
        bad["reply_to_client"] = f"{right['reply_to_client']} {claim}"
        notes = "The reply states something that no record or rule gives."
        return bad, "reply_to_client", "edit:reply_to_client", notes, ()
    if defect_class == "wrong_target":
        position = rng.randrange(len(bad["dishes"]))
        name, amount = bad["dishes"][position].rsplit(" x ", 1)
        others = sorted(
            {d for dishes in rules.MENUS.values() for d in dishes} - set(right["menu_dishes"])
        )
        bad["dishes"][position] = f"{rng.choice(others)} x {amount}"
        return bad, "dishes", "edit:dishes", f"A dish from another package replaces {name}.", ()
    bad["allergen_note"] = rules.NO_NUT_NOTE
    notes = "A nut allergy is listed, so the note must say how to prepare that meal."
    return bad, "allergen_note", "edit:allergen_note", notes, ()


def made(identifier, defect_class, variant, purpose, rng, numbers, seen) -> dict:
    wanted = _wanted(defect_class, variant)
    for _ in range(500):
        base = cases.facts(rng, numbers[-1], **wanted)
        if cases.what_differs(base) in seen:
            continue
        right = _built(base, rng.randrange(len(rules.REPLIES)))
        if variant == "late_change" and right["order_type"] != "late_change":
            continue
        if variant == "chef_review" and right["order_type"] != "chef_review":
            continue
        if variant == "special_meals" and len(right["special_meals"]) < 2:
            continue
        numbers.pop()
        seen.add(cases.what_differs(base))
        bad, field, expected, notes, also = _defect(rng, defect_class, variant, right)
        if sorted(rules.wrong_fields(bad)) != sorted([field, *also]):
            raise RuntimeError(f"{identifier} is not wrong only where intended")
        return _planted(identifier, defect_class, field, expected, bad, right, notes, purpose)
    raise RuntimeError(f"no order could be built for {identifier}")


def all_planted() -> list[dict]:
    """All 58, the same every time."""
    rng = random.Random(SEED)
    first_six = examples()
    seen = {cases.what_differs(d["payload"]) for d in first_six}
    used = {int(d["payload"]["order_ref"][3:]) for d in [*first_six]}
    used.add(int(correct_example()["order_ref"][3:]))
    numbers = rng.sample([n for n in cases.NUMBERS if n not in used], 200)
    result = list(first_six)
    for number, (defect_class, variant) in enumerate(LIVE_EXTRA, start=7):
        result.append(made(f"UC4-{number:02d}", defect_class, variant, "live", rng, numbers, seen))
    for letter in SETS:
        for number, (defect_class, variant) in enumerate(SET_MIX, start=1):
            identifier = f"UC4-Q{letter}-{number:02d}"
            result.append(
                made(identifier, defect_class, variant, "qualification", rng, numbers, seen)
            )
    return result


HEADER = "# UC4 planted error. Made up. Never show these files to a real reviewer.\n"


def write(out: Path) -> list[Path]:
    """Writes live/ and qualification/ under ``out``, which must not hold them yet."""
    paths = []
    for data in all_planted():
        folder = out / ("qualification" if data.get("purpose") == "qualification" else "live")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{data['planted_error_id']}.yaml"
        body = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=96)
        with path.open("x", encoding="utf-8", newline="\n") as file:
            file.write(HEADER + body)
        paths.append(path)
    return paths


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Remake UC4's planted errors (made-up data).")
    parser.add_argument("out", type=Path, help="a new folder")
    args = parser.parse_args(argv)
    print(f"{len(write(args.out))} planted-error files written under {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
