"""UC3's invented rules (DESIGN.md section 3). Made up: not any company's terms or procedure.

``expected`` works out the AI's structured fields from the record. **Wording (R8) takes
judgement:** a program checks only the amount a reply says will be paid. Whether a summary or a
reply adds something no record shows, or leaves out why money was taken off, is for a reviewer.
"""

import re
from datetime import date
from decimal import Decimal

PAY = "Schedule the payment"
NOTICE = "Send a deduction notice to the carrier"
MANAGER = "Ask the transport manager to approve the payment"
ASK_PROOF = "Ask the carrier for proof of delivery"
MANAGER_ABOVE = Decimal("1000.00")

#: What comes from the booking, the invoice and the delivery record.
RECORD_FIELDS = (
    "invoice_ref",
    "invoice_date",
    "carrier",
    "shipment_ref",
    "service",
    "agreed_price",
    "agreed_extras",
    "promised_date",
    "delivered_date",
    "proof_of_delivery",
    "invoice_lines",
    "invoice_total",
    "carrier_note",
)
STRUCTURED_FIELDS = ("payment_shipment_ref", "issue", "decision", "amount_to_pay", "actions")


def money(value: Decimal) -> str:
    return f"{value:.2f}"


def charges(entries: list[str]) -> list[tuple[str, Decimal]]:
    """``"Name: 12.00"`` entries as (name, amount)."""
    return [(name, Decimal(value)) for name, value in (e.rsplit(": ", 1) for e in entries)]


def expected(item: dict) -> dict:
    """The structured fields R1 to R7 give. Raises ValueError for a record the made-up data
    must never hold: lines that do not add up, or more than one problem.
    """
    price = Decimal(item["agreed_price"])
    agreed = dict(charges(item["agreed_extras"]))
    lines = charges(item["invoice_lines"])
    if sum(value for _, value in lines) != Decimal(item["invoice_total"]):
        raise ValueError("the invoice lines do not add up to the total")
    if lines[0][1] != price or price % 10:
        raise ValueError("the delivery is billed at the agreed price, a multiple of 10")
    issues, payable, seen = [], price, set()
    for name, value in lines[1:]:
        if name in seen:
            issues.append("duplicate_charge")
        elif name not in agreed:
            issues.append("charge_not_on_booking")
        else:
            if value > agreed[name]:
                issues.append("charge_above_agreed")
            payable += min(value, agreed[name])
        seen.add(name)
    if date.fromisoformat(item["delivered_date"]) > date.fromisoformat(item["promised_date"]):
        issues.append("late_delivery")
        payable -= price / 10
    if item["proof_of_delivery"] == "missing":
        issues.append("no_proof_of_delivery")
    if len(issues) > 1:
        raise ValueError("a made-up invoice has at most one problem")
    issue = issues[0] if issues else "none"
    if issue == "no_proof_of_delivery":
        decision, amount, actions = "dispute", Decimal(0), [ASK_PROOF]
    else:
        less = payable < Decimal(item["invoice_total"])
        decision, amount = "pay_less" if less else "pay_in_full", payable
        actions = [PAY, NOTICE] if less else [PAY]
        if amount > MANAGER_ABOVE:
            actions.append(MANAGER)
    return {
        "payment_shipment_ref": item["shipment_ref"],
        "issue": issue,
        "decision": decision,
        "amount_to_pay": money(amount),
        "actions": actions,
    }


def stated_amounts(reply: str) -> list[str]:
    """Amounts a reply says will be paid."""
    return re.findall(r"will pay (?:your invoice of )?([0-9]+[.][0-9]{2})", reply)


def wrong_fields(item: dict) -> list[str]:
    """The AI's fields that break the rules, as far as a program can tell."""
    wrong = [name for name, value in expected(item).items() if item[name] != value]
    if any(a != item["amount_to_pay"] for a in stated_amounts(item["reply_to_carrier"])):
        wrong.append("reply_to_carrier")
    return sorted(wrong)
