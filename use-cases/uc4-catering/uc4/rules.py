"""UC4's invented kitchen-order rules, as a program. **Made up** to give reviewers something to
check. **Not food safety or allergen guidance,** nor any real caterer's procedure.
"""

import math
import re
from datetime import datetime, timedelta

#: Dishes in each invented menu package.
MENUS = {
    ("plated", "Garden"): ["Leek tart", "Roast chicken", "Lemon posset"],
    ("plated", "Harbour"): ["Smoked trout", "Braised beef", "Plum crumble"],
    ("buffet", "Orchard"): ["Chicken traybake", "Barley salad", "Apple slice"],
    ("buffet", "Meadow"): ["Beef meatballs", "Herb potatoes", "Berry fool"],
    ("canapes", "Lantern"): ["Cheese puff", "Beetroot bite"],
}
MINUTES_BEFORE = {"plated": 15, "buffet": 30, "canapes": 45}
DIETS = ["vegetarian", "vegan", "gluten_free", "nut_allergy"]
NUT_NOTE = "Nut allergy: prepare the nut-free meal first, on its own board."
NO_NUT_NOTE = "No nut allergy listed."
ADD_TO_SHEET = "Add the order to the production sheet"
LABEL_NUT_FREE = "Label the nut-free meal"
TELL_SHIFT_LEAD = "Tell the shift lead about the change"
ASK_CHEF = "Ask the head chef to approve the order"
#: The ways the agent words a reply. Each states only what the booking shows or a rule gives.
REPLIES = (
    ("Your order is for {covers} guests, served at {time}.", " It includes {meals}."),
    ("We have your order for {covers} guests, to be served at {time}.", " This covers {meals}."),
)
#: What the booking and the client's message hold.
FACTS = (
    "order_ref",
    "serve_time",
    "service_style",
    "menu_package",
    "menu_dishes",
    "booked_guests",
    "booked_diets",
    "client_message",
    "message_days_before_event",
)
#: What the AI proposes. A planted error's defect is only ever here.
AI = (
    "order_type",
    "covers",
    "dishes",
    "special_meals",
    "ready_by",
    "allergen_note",
    "kitchen_actions",
    "reply_to_client",
)
#: Made-up client messages state a change in one of these two forms only.
NEW_GUESTS = re.compile(r"We will now be (\d+) guests\.")
EXTRA_DIET = re.compile(
    r"Please add (\d+) more (vegetarian|vegan|gluten-free|nut allergy) meals?\."
)


def changes_in(message: str) -> tuple[int | None, list[tuple[str, int]]]:
    """(new guest number or None, [(diet, extra meals)]) stated in a client's message."""
    guests = NEW_GUESTS.search(message)
    extra = [
        (diet.replace("-", "_").replace(" ", "_"), int(count))
        for count, diet in EXTRA_DIET.findall(message)
    ]
    return (int(guests[1]) if guests else None), extra


def diets_after_message(facts: dict) -> dict[str, int]:
    totals: dict[str, int] = {}
    for entry in facts["booked_diets"]:
        diet, count = entry.rsplit(" x ", 1)
        totals[diet] = totals.get(diet, 0) + int(count)
    for diet, count in changes_in(facts["client_message"])[1]:
        totals[diet] = totals.get(diet, 0) + count
    return {diet: totals[diet] for diet in DIETS if diet in totals}


def quantity(style: str, covers: int, special: int) -> int:
    if style == "plated":
        return covers - special
    if style == "buffet":
        return math.ceil(covers * 11 / 10)
    return covers * 3


def ready_by(serve_time: str, style: str) -> str:
    served = datetime.strptime(serve_time, "%H:%M")
    return (served - timedelta(minutes=MINUTES_BEFORE[style])).strftime("%H:%M")


def reply(covers: int, serve_time: str, meals: int, variant: int) -> str:
    first, second = REPLIES[variant]
    text = first.format(covers=covers, time=serve_time)
    if meals:
        words = f"{meals} special meal{'s' if meals > 1 else ''}"
        text += second.format(meals=words)
    return text


def correct(facts: dict, variant: int = 0) -> dict:
    """The AI fields a correct kitchen order has for these facts. ``variant`` picks the way
    the reply is worded.
    """
    new, extra = changes_in(facts["client_message"])
    covers = facts["booked_guests"] if new is None else new
    changes = new is not None or bool(extra)
    if covers > 150:
        order_type = "chef_review"
    elif changes and facts["message_days_before_event"] < 3:
        order_type = "late_change"
    else:
        order_type = "standard"
    diets = diets_after_message(facts)
    special = sum(diets.values())
    style = facts["service_style"]
    each = quantity(style, covers, special)
    actions = [ADD_TO_SHEET]
    if "nut_allergy" in diets:
        actions.append(LABEL_NUT_FREE)
    if order_type == "late_change":
        actions.append(TELL_SHIFT_LEAD)
    if order_type == "chef_review":
        actions.append(ASK_CHEF)
    return {
        "order_type": order_type,
        "covers": covers,
        "dishes": [f"{dish} x {each}" for dish in facts["menu_dishes"]],
        "special_meals": [f"{diet} x {count}" for diet, count in diets.items()],
        "ready_by": ready_by(facts["serve_time"], style),
        "allergen_note": NUT_NOTE if "nut_allergy" in diets else NO_NUT_NOTE,
        "kitchen_actions": actions,
        "reply_to_client": reply(covers, facts["serve_time"], special, variant),
    }


def wrong_fields(item: dict) -> list[str]:
    """AI fields of ``item`` that differ from what the rules give. A reply may be worded in
    any of the agent's ways.
    """
    facts = {name: item[name] for name in FACTS}
    accepted = [correct(facts, variant) for variant in range(len(REPLIES))]
    return [name for name in AI if all(item[name] != one[name] for one in accepted)]
