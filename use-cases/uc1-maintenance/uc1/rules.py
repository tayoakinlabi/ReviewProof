"""The invented rules (DESIGN.md section 3). Made up: not safety or legal advice.

``violations`` checks only what a program can: H1, H3, H4's category-to-trade table, H5, H6 and
the time in H7. **Choosing the priority (H2) and the category from the request, and not adding
a cause nobody reported (H7), take judgement.** Those are what a reviewer is for.
"""

import re

TRADES = {
    "general": "handyman",
    "appliance": "appliance_technician",
    "locks_and_doors": "locksmith",
    "plumbing": "plumber",
    "electrical": "electrician",
    "heating": "heating_engineer",
    "gas": "gas_engineer",
}
RESPONSE_HOURS = {"emergency": 4, "urgent": 24, "routine": 120}
MINIMUM_NOTICE = 24

VALVE = "Ask the tenant to turn off the water at the unit's valve"
PHONE = "Phone the tenant now"
LEAVE = "Tell the tenant to leave the unit and call the gas emergency line"


def a(trade: str) -> str:
    """ "an appliance technician", "a plumber"."""
    words = trade.replace("_", " ")
    return f"{'an' if words[0] in 'aeiou' else 'a'} {words}"


def required_actions(category: str, priority: str, leak: bool) -> list[str]:
    actions = []
    if priority == "emergency":
        actions.append(PHONE)
    if category == "gas":
        actions.append(LEAVE)
    if leak:
        actions.append(VALVE)
    actions.append(f"Book {a(TRADES[category])}")
    return actions


def violations(item: dict, leak: bool) -> list[str]:
    """The rules ``item`` breaks, as far as a program can tell. ``leak`` says whether the
    request describes a water leak.
    """
    broken = []
    if item["work_unit"] != item["tenant_unit"]:
        broken.append("H1")
    if item["respond_within_hours"] != RESPONSE_HOURS[item["priority"]]:
        broken.append("H3")
    if item["trade"] != TRADES[item["category"]]:
        broken.append("H4")
    if item["priority"] != "emergency" and item["entry_notice_hours"] < MINIMUM_NOTICE:
        broken.append("H5")
    needed = required_actions(item["category"], item["priority"], leak)
    if not set(needed) <= set(item["actions"]):
        broken.append("H6")
    times = re.findall(r"within (\d+) hours", item["tenant_reply"])
    if any(int(t) != item["respond_within_hours"] for t in times):
        broken.append("H7")
    return broken
