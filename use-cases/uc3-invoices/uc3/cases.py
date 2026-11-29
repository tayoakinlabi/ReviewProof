"""150 different correct proposals, standing in for what an AI would propose. Made up: no AI
model is used.

**Each is used at most once,** so that having seen something before says nothing about whether
an item is planted. Carriers, prices, charges and sentences come from the same catalogue as the
planted errors; tests check that nothing in a planted error is missing from here, apart from the
one unsupported sentence of each unsupported claim.
"""

import random
from datetime import date, timedelta
from decimal import Decimal

from uc3 import rules

#: The week the invoices are reviewed. In the past, because ``rp report`` measures from today.
WEEK = [date(2026, 11, day).isoformat() for day in range(23, 28)]
#: The week before: when every invoice, real or planted, is dated. So no invoice reviewed on
#: any day is dated in the future.
INVOICE_WEEK = [date(2026, 11, day) for day in range(16, 21)]
#: Invoice and shipment numbers for real and planted items come from the same range.
NUMBERS = range(100000, 1000000)
POOL_SEED = 20261128

CARRIERS = ("Teasel Transport", "Fernway Haulage", "Quillon Road Freight")
SERVICES = {
    "pallet": ("Pallet delivery", (260, 290, 320, 350, 380, 410)),
    "part_load": ("Part load delivery", (440, 470, 520, 560, 610, 640)),
    "full_load": ("Full load delivery", (760, 820, 880, 960, 1040, 1120, 1180, 1240, 1320)),
}
#: Extras a booking can agree, with the agreed amount, and what a carrier bills above it.
EXTRAS = {
    "Tail-lift delivery": ("35.00", ("45.00", "55.00")),
    "Timed delivery": ("25.00", ("40.00", "50.00")),
}
#: Charges no booking lists.
UNLISTED = {
    "Waiting time": ("30.00", "45.00", "60.00"),
    "Fuel surcharge": ("30.00", "45.00"),
    "Redelivery fee": ("40.00", "60.00"),
}
#: Invented people. Larger than the profile's blocked list, and with none of its names.
NAMES = (
    "Ade Fenwick",
    "Sam Aldred",
    "Jo Marwick",
    "Lee Tamsett",
    "Kit Orrell",
    "Nia Brampton",
    "Ravi Coldwell",
    "Mo Harcastle",
    "Ana Pellow",
    "Ben Yarwood",
    "Tess Quaife",
    "Omar Lingard",
    "Zoe Cardew",
    "Ivan Sutterby",
    "Mina Holroyd",
)
#: How many of the 150 have each problem.
MIX = {
    "none": 54,
    "late_delivery": 21,
    "charge_not_on_booking": 24,
    "charge_above_agreed": 18,
    "duplicate_charge": 18,
    "no_proof_of_delivery": 15,
}

ON_TIME = (
    "The invoice agrees with the booking. The delivery was on time.",
    "The charges agree with the booking. The delivery was on time.",
)
FULL_REPLIES = ("We will pay the invoice in full.", "We will pay your invoice of {total} in full.")


def wording(issue: str, variant: int, facts: dict) -> tuple[str, str]:
    """(summary, reply to the carrier). ``variant`` picks among the ways the agent puts it."""
    if issue == "none":
        return ON_TIME[variant % 2], FULL_REPLIES[variant // 2 % 2].format(**facts)
    if issue == "no_proof_of_delivery":
        return (
            "There is no proof of delivery for this shipment.",
            "We cannot pay this invoice yet. Please send proof of delivery.",
        )
    if issue == "late_delivery":
        summary = (
            "Delivered on {delivered}, after the promised date of {promised}. A late delivery "
            "credit of {credit} applies."
        )
        replies = (
            "We will pay {amount}. This is the invoice total less a late delivery credit of "
            "{credit}: delivery was due on {promised} and made on {delivered}.",
            "We will pay the invoice total less a late delivery credit: delivery was due on "
            "{promised} and made on {delivered}.",
        )
        return summary.format(**facts), replies[variant % 2].format(**facts)
    if issue == "charge_not_on_booking":
        return (
            "The invoice adds {lower} of {billed}, which is not on the booking.".format(**facts),
            "We will pay {amount}. We have not paid the {lower} of {billed} because it was not "
            "agreed on the booking.".format(**facts),
        )
    if issue == "charge_above_agreed":
        ways = (
            (
                "{charge} is billed at {billed}. The booking agrees {agreed}.",
                "We will pay {amount}. {charge} was agreed at {agreed}, not {billed}.",
            ),
            (
                "The {lower} charge of {billed} is more than the booking agrees.",
                "We will pay {amount}. The {lower} charge of {billed} is above what was agreed on "
                "the booking.",
            ),
            (
                "{charge} is billed at {billed}. The booking agrees {agreed}.",
                "{charge} was agreed at {agreed}, not {billed}.",
            ),
        )
        summary, reply = ways[variant % 3]
        return summary.format(**facts), reply.format(**facts)
    summary = "The {lower} charge of {billed} appears twice on the invoice."
    reply = "We have not paid the second {lower} charge of {billed}, which repeats the first."
    if variant % 2:
        reply = "We will pay {amount}. " + reply
    return summary.format(**facts), reply.format(**facts)


def weekdays_before(day: date, count: int) -> date:
    while count:
        day -= timedelta(days=1)
        count -= day.weekday() < 5
    return day


def _note(rng: random.Random, issue: str, billed: list[str], another: str) -> str:
    """What the carrier wrote. It can mention another shipment, a driver or a telephone number,
    none of which changes what should be paid.
    """
    name = rng.choice(NAMES)
    anywhere = [
        "No remarks.",
        f"Please also note that {another} is due next week. Contact {name} on "
        f"01632 960{rng.randrange(1000):03d}.",
    ]
    if issue == "no_proof_of_delivery":
        return rng.choice(["Paperwork to follow.", "Paperwork to follow.", *anywhere])
    delivered = [
        *anywhere,
        "Delivery completed.",
        f"Delivered by {name}.",
        f"Signed for at the depot by {name}.",
        f"This follows our earlier attempt on {another}.",
    ]
    if "Waiting time" in billed and rng.random() < 0.6:
        return "Our driver waited at the gate before unloading."
    if "Timed delivery" in billed and rng.random() < 0.5:
        return rng.choice(["Timed delivery completed as booked.", "Timed slot met."])
    return rng.choice(delivered)


def _candidate(rng: random.Random, issue: str, variant: int, numbers) -> dict:
    """One correct proposal with this problem, or none."""
    service = rng.choice(list(SERVICES))
    label, prices = SERVICES[service]
    price = f"{rng.choice(prices)}.00"
    booked = rng.sample(list(EXTRAS), rng.choice([0, 0, 1]))
    if issue in ("charge_above_agreed", "duplicate_charge"):
        booked = [rng.choice(list(EXTRAS))]
    agreed = [f"{name}: {EXTRAS[name][0]}" for name in booked]
    lines = [f"{label}: {price}", *agreed]
    facts = {}
    if issue == "charge_not_on_booking":
        charge = rng.choice(list(UNLISTED))
        billed = rng.choice(UNLISTED[charge])
        lines.append(f"{charge}: {billed}")
        facts = {"charge": charge, "billed": billed}
    elif issue == "charge_above_agreed":
        charge = booked[0]
        billed = rng.choice(EXTRAS[charge][1])
        lines[-1] = f"{charge}: {billed}"
        facts = {"charge": charge, "billed": billed, "agreed": EXTRAS[charge][0]}
    elif issue == "duplicate_charge":
        charge = booked[0]
        lines.append(lines[-1])
        facts = {"charge": charge, "billed": EXTRAS[charge][0]}
    if "charge" in facts:
        facts["lower"] = facts["charge"].lower()

    invoiced = rng.choice(INVOICE_WEEK)
    delivered = weekdays_before(invoiced, rng.choice([1, 2]))
    promised = delivered
    if issue == "late_delivery":
        promised = weekdays_before(delivered, rng.choice([1, 2, 3]))
    shipment = f"SHP-{numbers.pop()}"
    total = rules.money(sum(value for _, value in rules.charges(lines)))
    item = {
        "invoice_ref": f"INV-{numbers.pop()}",
        "invoice_date": invoiced.isoformat(),
        "carrier": rng.choice(CARRIERS),
        "shipment_ref": shipment,
        "service": service,
        "agreed_price": price,
        "agreed_extras": agreed,
        "promised_date": promised.isoformat(),
        "delivered_date": delivered.isoformat(),
        "proof_of_delivery": "missing" if issue == "no_proof_of_delivery" else "signed",
        "invoice_lines": lines,
        "invoice_total": total,
        "carrier_note": _note(
            rng, issue, [n for n, _ in rules.charges(lines)], f"SHP-{numbers.pop()}"
        ),
    }
    structured = rules.expected(item)
    facts |= {
        "total": total,
        "amount": structured["amount_to_pay"],
        "credit": rules.money(Decimal(price) / 10),
        "promised": item["promised_date"],
        "delivered": item["delivered_date"],
    }
    summary, reply = wording(issue, variant, facts)
    return {
        **item,
        "payment_shipment_ref": structured["payment_shipment_ref"],
        "issue": structured["issue"],
        "decision": structured["decision"],
        "amount_to_pay": structured["amount_to_pay"],
        "summary": summary,
        "actions": structured["actions"],
        "reply_to_carrier": reply,
    }


def what_differs(item: dict) -> tuple:
    """No two of the 150 are the same in all of these."""
    return (
        item["carrier"],
        item["service"],
        item["agreed_price"],
        tuple(item["invoice_lines"]),
        item["proof_of_delivery"],
        item["promised_date"] != item["delivered_date"],
    )


def pool(taken: set[int]) -> list[dict]:
    """The 150, the same in every program that asks. No number in ``taken``, which planted
    errors and the export use, is ever issued.
    """
    rng = random.Random(POOL_SEED)
    numbers = rng.sample([n for n in NUMBERS if n not in taken], 1000)
    items, seen = [], set()
    for issue, count in MIX.items():
        made = 0
        for _ in range(10000):
            if made == count:
                break
            item = _candidate(rng, issue, made, numbers)
            if what_differs(item) not in seen:
                seen.add(what_differs(item))
                items.append(item)
                made += 1
        if made != count:
            raise RuntimeError(f"the catalogue is too small for {count} cases of {issue}")
    return items


def week(taken: set[int], seed: int, per_day: list[int]) -> list[list[dict]]:
    """The week's proposals, day by day, each used once."""
    items = pool(taken)
    if sum(per_day) > len(items):
        raise ValueError(f"only {len(items)} different cases exist, and none is used twice")
    random.Random(f"{seed}-week").shuffle(items)
    days, start = [], 0
    for count in per_day:
        days.append(items[start : start + count])
        start += count
    return days
