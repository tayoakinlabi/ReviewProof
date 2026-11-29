"""Made-up kitchen orders, standing in for what an AI would propose. No AI model is used.

**No correct order is used twice,** live or in a qualification session, so that having seen
something before says nothing about whether an item is planted. Planted errors are built from
the same menus, times, numbers and message sentences.
"""

import random

from uc4 import rules

POOL_SEED = 20261128
POOL_SIZE = 300
#: The first of the pool are the correct items of qualification sessions; the rest are live.
SESSION_ITEMS = 40
#: Order numbers of real, session and planted items come from this one range.
NUMBERS = range(100000, 1000000)
SERVE_TIMES = {
    "plated": ("12:00", "12:30", "13:00", "13:15", "18:30", "19:00", "19:30", "20:00"),
    "buffet": ("12:00", "12:30", "13:00", "13:15", "17:30", "18:00", "18:30"),
    "canapes": ("16:30", "17:00", "17:30", "18:00", "19:00"),
}

#: Messages that change nothing about the meal.
NOTHING_CHANGES = (
    "Looking forward to the day. Nothing has changed on our side.",
    "Could the room be open a little early? No changes to the meal.",
    "All fine on our side, thank you.",
)
ASKS_ABOUT_NUTS = "Do the bites come with any nuts? Just asking for the invitations."
MORE_GUESTS = ("Our team has grown.", "Hello, good news: more colleagues can come.")
FEWER_GUESTS = ("Some colleagues have had to drop out.", "A few people can no longer make it.")
NUT_LEAD = "One guest has told us about an allergy."
DIET_LEAD = "We have heard from more guests about food."
CLOSINGS = ("", " Thank you.")


def _diet_word(diet: str, count: int) -> str:
    word = {"gluten_free": "gluten-free", "nut_allergy": "nut allergy"}.get(diet, diet)
    return f"Please add {count} more {word} meal{'s' if count > 1 else ''}."


def message(
    rng: random.Random,
    style: str,
    booked: int,
    new_guests: int | None = None,
    extra: tuple[str, int] | None = None,
) -> str:
    """A client's message built from the catalogue's sentences."""
    if new_guests is None and extra is None:
        plain = list(NOTHING_CHANGES)
        if style == "canapes":
            plain.append(ASKS_ABOUT_NUTS)
        return rng.choice(plain)
    parts = []
    if new_guests is not None:
        lead = rng.choice(MORE_GUESTS if new_guests > booked else FEWER_GUESTS)
        parts.append(f"{lead} We will now be {new_guests} guests.")
    if extra is not None:
        diet, count = extra
        lead = NUT_LEAD if diet == "nut_allergy" and count == 1 else DIET_LEAD
        parts.append(f"{lead} {_diet_word(diet, count)}")
    return " ".join(parts) + rng.choice(CLOSINGS)


def facts(
    rng: random.Random,
    number: int,
    *,
    style: str | None = None,
    booked: int | None = None,
    diets: int | None = None,
    nut: bool | None = None,
    change: str | None = None,
    days: int | None = None,
    large: bool | None = None,
) -> dict:
    """One booking and message. Anything not given is drawn."""
    style = style or rng.choice(sorted(rules.MINUTES_BEFORE))
    package = rng.choice(sorted(p for s, p in rules.MENUS if s == style))
    if change is None:
        change = rng.choices(["none", "guests", "diet", "both"], [50, 25, 20, 5])[0]
    if large is None:
        large = booked is None and rng.random() < 0.14
    if booked is None:
        booked = rng.randrange(146, 191) if large else rng.randrange(20, 146)
    if days is None:
        close = change != "none" and rng.random() < 0.4
        days = rng.randrange(1, 3) if close else rng.randrange(3, 22)
    count = rng.choices([0, 1, 2, 3], [20, 40, 30, 10])[0] if diets is None else diets
    chosen = rng.sample(rules.DIETS, count)
    if nut is True and "nut_allergy" not in chosen:
        chosen = [*chosen[1:], "nut_allergy"] if chosen else ["nut_allergy"]
    if nut is False:
        chosen = [d for d in chosen if d != "nut_allergy"]
    booked_diets = [
        f"{d} x {1 if d == 'nut_allergy' else rng.randrange(1, 7)}"
        for d in rules.DIETS
        if d in chosen
    ]
    new_guests = extra = None
    if change in ("guests", "both"):
        step = rng.choice([-1, 1, 1]) * rng.randrange(2, 13)
        if large and booked + step <= 150:
            step = abs(step) + max(0, 151 - booked)
        new_guests = max(15, booked + step)
    if change in ("diet", "both"):
        diet = rng.choice(rules.DIETS)
        extra = (diet, 1 if diet == "nut_allergy" else rng.randrange(1, 4))
    return {
        "order_ref": f"KO-{number}",
        "serve_time": rng.choice(SERVE_TIMES[style]),
        "service_style": style,
        "menu_package": package,
        "menu_dishes": list(rules.MENUS[style, package]),
        "booked_guests": booked,
        "booked_diets": booked_diets,
        "client_message": message(rng, style, booked, new_guests, extra),
        "message_days_before_event": days,
    }


def what_differs(item: dict) -> tuple:
    """No two orders, correct or planted, are the same in all of these."""
    return (
        item["menu_package"],
        item["serve_time"],
        item["booked_guests"],
        tuple(item["booked_diets"]),
        item["client_message"],
    )


def pool(taken_numbers: set[int], taken_cases: set[tuple]) -> list[dict]:
    """The correct orders, the same in every program that asks. No number or case that a
    planted error holds is ever issued.
    """
    rng = random.Random(POOL_SEED)
    numbers = rng.sample([n for n in NUMBERS if n not in taken_numbers], 2 * POOL_SIZE)
    items, seen = [], set(taken_cases)
    while len(items) < POOL_SIZE:
        built = facts(rng, numbers.pop())
        if what_differs(built) in seen:
            continue
        seen.add(what_differs(built))
        items.append({**built, **rules.correct(built, rng.randrange(len(rules.REPLIES)))})
    return items
