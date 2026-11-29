"""40 correct work-order proposals, written by hand, standing in for what an AI would propose.
Every name, unit and request is made up. No AI model is used.

Priority, category and whether there is a water leak were judged by hand from each request.
Everything else follows from the rules.
"""

import random
from datetime import date

from uc1 import rules

#: The simulated week. In the past, because ``rp report`` measures from today.
WEEK = [date(2026, 11, day).isoformat() for day in range(16, 21)]
#: Request numbers for real and planted items come from one range, so neither stands out.
NUMBERS = range(1001, 2000)

E, U, R = "emergency", "urgent", "routine"

# fmt: off
# (unit, request, summary, category, priority, water leak)
CORRECT = [
    ("2B", "Water is dripping from under my kitchen sink. I put a bowl under it and the bowl is catching it all.", "Water is dripping from under the kitchen sink. A bowl is catching all of it.", "plumbing", U, True),
    ("4A", "The pipe behind my washbasin is leaking slowly into a bucket.", "A pipe behind the washbasin is leaking slowly into a bucket.", "plumbing", U, True),
    ("1C", "My toilet cistern is leaking onto a towel. The towel is soaking it up.", "The toilet cistern is leaking onto a towel, which is soaking it up.", "plumbing", U, True),
    ("5D", "There is a small leak where the shower hose joins the wall. It stops when the shower is off.", "A small leak where the shower hose joins the wall stops when the shower is off.", "plumbing", U, True),
    ("3A", "My only toilet will not flush at all.", "The only toilet in the unit does not flush.", "plumbing", U, False),
    ("6C", "The toilet is blocked and it is the only one in my flat.", "The only toilet in the unit is blocked.", "plumbing", U, False),
    ("2D", "Water is pouring from a burst joint under the bath and I cannot stop it.", "Water is pouring from a joint under the bath and the tenant cannot stop it.", "plumbing", E, True),
    ("4B", "My kitchen sink drains very slowly.", "The kitchen sink drains very slowly.", "plumbing", R, False),
    ("1A", "The water pressure in my shower has been low for a week.", "Water pressure in the shower has been low for a week.", "plumbing", R, False),
    ("5A", "A pipe in my hall knocks loudly when the tap is turned off.", "A pipe in the hall knocks loudly when a tap is turned off.", "plumbing", R, False),
    ("3B", "A socket in my living room is sparking when I plug anything in.", "A living room socket sparks when something is plugged in.", "electrical", E, False),
    ("6D", "There is a burning smell coming from the light switch in my hall.", "A burning smell is coming from the hall light switch.", "electrical", E, False),
    ("1B", "The ceiling light in my kitchen has stopped working. I changed the bulb.", "The kitchen ceiling light does not work with a new bulb.", "electrical", R, False),
    ("4D", "My doorbell does not ring.", "The doorbell does not ring.", "electrical", R, False),
    ("2A", "One socket in my bedroom has stopped working. The others are fine.", "One bedroom socket does not work. The others do.", "electrical", R, False),
    ("5C", "The bathroom light flickers now and then.", "The bathroom light flickers occasionally.", "electrical", R, False),
    ("3C", "None of my radiators are warm and the flat is cold.", "No radiator in the unit is warm.", "heating", U, False),
    ("6A", "My heating has not come on since yesterday evening.", "The heating has not come on since yesterday evening.", "heating", U, False),
    ("1D", "I have had no hot water since this morning.", "No hot water in the unit since this morning.", "heating", U, False),
    ("4C", "The hot taps only run cold.", "The hot taps run only cold water.", "heating", U, False),
    ("2C", "The screen on my heating thermostat is very dim but the heating works.", "The thermostat screen is dim. The heating works.", "heating", R, False),
    ("5B", "I can smell gas near my cooker.", "The tenant can smell gas near the cooker.", "gas", E, False),
    ("3D", "There is a smell of gas in my hallway.", "The tenant can smell gas in the hallway.", "gas", E, False),
    ("6B", "My flat smells of gas.", "The tenant reports that the unit smells of gas.", "gas", E, False),
    ("1A", "My fridge has stopped cooling.", "The fridge has stopped cooling.", "appliance", U, False),
    ("4B", "The fridge is warm inside and the light is off.", "The fridge is warm inside and its light is off.", "appliance", U, False),
    ("2A", "The oven door does not close properly.", "The oven door does not close properly.", "appliance", R, False),
    ("5D", "My washing machine stops halfway through every cycle.", "The washing machine stops halfway through each cycle.", "appliance", R, False),
    ("3A", "The extractor fan in my bathroom has stopped.", "The bathroom extractor fan has stopped.", "appliance", R, False),
    ("6C", "My front door lock is broken and the door will not lock at all.", "The front door lock is broken and the door cannot be locked.", "locks_and_doors", E, False),
    ("1C", "The key snapped and now I cannot lock my front door.", "A key snapped and the front door cannot be locked.", "locks_and_doors", E, False),
    ("4A", "I have lost the key to my mailbox.", "The tenant has lost the mailbox key.", "locks_and_doors", R, False),
    ("2D", "The lock on my balcony door is stiff but it still locks.", "The balcony door lock is stiff but still locks.", "locks_and_doors", R, False),
    ("5A", "A kitchen drawer front has come off.", "A kitchen drawer front has come off.", "general", R, False),
    ("3B", "The bedroom door sticks on the carpet.", "The bedroom door sticks on the carpet.", "general", R, False),
    ("6D", "A floor tile in my bathroom is cracked.", "A bathroom floor tile is cracked.", "general", R, False),
    ("1B", "Paint is peeling on my living room wall.", "Paint is peeling on a living room wall.", "general", R, False),
    ("4D", "The curtain rail in my bedroom is loose.", "The bedroom curtain rail is loose.", "general", R, False),
    ("2B", "A shelf in the hall cupboard has fallen down.", "A shelf in the hall cupboard has fallen down.", "general", R, False),
    ("5C", "The towel rail has come away from the bathroom wall.", "The towel rail has come away from the bathroom wall.", "general", R, False),
]
# fmt: on


def reply(category: str, priority: str, leak: bool, with_time: bool) -> str:
    """The reply template. Planted errors use the same wording, so that it gives nothing away."""
    parts = ["Thank you."]
    if leak:
        parts.append("Please turn off the water at your unit's valve.")
    if priority == "emergency":
        parts.append("We will phone you now.")
    else:
        who = rules.a(rules.TRADES[category]).capitalize()
        when = (
            f" will visit within {rules.RESPONSE_HOURS[priority]} hours."
            if with_time
            else " will be booked."
        )
        parts.append(who + when)
    return " ".join(parts)


def build(index: int, number: int, received_on: str) -> tuple[dict, bool]:
    """Correct proposal ``index`` as one request: (item, whether there is a water leak)."""
    unit, request, summary, category, priority, leak = CORRECT[index]
    item = {
        "request_id": f"MR-2026-{number:04d}",
        "received_on": received_on,
        "tenant_unit": unit,
        "request_text": request,
        "work_unit": unit,
        "problem_summary": summary,
        "category": category,
        "priority": priority,
        "trade": rules.TRADES[category],
        "respond_within_hours": rules.RESPONSE_HOURS[priority],
        "entry_notice_hours": 0 if priority == "emergency" else (48 if index % 7 == 3 else 24),
        "actions": rules.required_actions(category, priority, leak),
        "tenant_reply": reply(category, priority, leak, with_time=index % 4 == 1),
    }
    return item, leak


class Requests:
    """A stream of correct proposals with request numbers that no planted error uses."""

    def __init__(self, taken: set[int], seed: int):
        rng = random.Random(seed)
        free = [n for n in NUMBERS if n not in taken]
        rng.shuffle(free)
        self._numbers = iter(free)
        self._rng = rng
        self._order: list[int] = []

    def next(self, received_on: str) -> dict:
        if not self._order:  # every proposal once, in a new order, before any repeats
            self._order = list(range(len(CORRECT)))
            self._rng.shuffle(self._order)
        return build(self._order.pop(), next(self._numbers), received_on)[0]
