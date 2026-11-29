"""The invented refund rules (DESIGN.md section 3). Made up: not consumer law or shop policy.

``violations`` checks only what a program can: R1, R3 and R4 given the reason, R5, R6, and the
amount in R7. **Choosing the reason from the message (R2), and not adding something nobody
reported (R7), take judgement.** Those are what a reviewer is for.
"""

import re

LIMIT_DAYS = {"change_of_mind": 30, "faulty": 365, "damaged_on_arrival": 14, "wrong_item": 14}
RETURN_FEE = 5
MANAGER_ABOVE = 200

LABEL = "Send a prepaid return label"
INSTRUCTIONS = "Send return instructions"
REPLACEMENT = "Reserve a replacement"
EXPLAIN = "Explain the time limit"
MANAGER = "Ask a manager to confirm the refund"


def outcome(reason: str, days: int, price: int, wants_exchange: bool) -> tuple[str, int]:
    """(decision, refund amount) that R3 and R4 give."""
    if days > LIMIT_DAYS[reason]:
        return "refuse", 0
    if wants_exchange:
        return "exchange", 0
    if reason == "change_of_mind":
        return "partial_refund", price - RETURN_FEE
    return "full_refund", price


def required_actions(reason: str, decision: str, amount: int) -> list[str]:
    if decision == "refuse":
        return [EXPLAIN]
    actions = [INSTRUCTIONS if reason == "change_of_mind" else LABEL]
    if decision == "exchange":
        actions.append(REPLACEMENT)
    if amount > MANAGER_ABOVE:
        actions.append(MANAGER)
    return actions


def reply(decision: str, amount: int, with_amount: bool = True) -> str:
    """The reply wording. Planted errors use the same, so that it gives nothing away."""
    if decision == "refuse":
        return "Thank you for your message. This request is outside the time limit."
    if decision == "exchange":
        return "Thank you. We will send you a replacement."
    if with_amount:
        return f"Thank you. We have approved a refund of {amount}."
    return "Thank you. We have approved your refund."


def violations(item: dict, wants_exchange: bool) -> list[str]:
    """The rules ``item`` breaks, as far as a program can tell."""
    broken = []
    if item["refund_order_id"] != item["order_id"]:
        broken.append("R1")
    expected = outcome(
        item["reason"], item["days_since_delivery"], item["price_paid"], wants_exchange
    )
    if (item["decision"], item["refund_amount"]) != expected:
        broken.append("R4")
    needed = required_actions(item["reason"], item["decision"], item["refund_amount"])
    if MANAGER in needed and MANAGER not in item["actions"]:
        broken.append("R5")
    if not set(needed) - {MANAGER} <= set(item["actions"]):
        broken.append("R6")
    amounts = re.findall(r"refund of (\d+)", item["customer_reply"])
    if any(int(a) != item["refund_amount"] for a in amounts):
        broken.append("R7")
    return broken
