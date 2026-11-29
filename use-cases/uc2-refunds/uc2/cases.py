"""40 correct refund proposals, written by hand, standing in for what an AI would propose.
Every customer, order and product is made up. No AI model is used.

The reason, and whether the customer asks for a replacement, were judged by hand from each
message. Everything else follows from the rules.
"""

import random
from datetime import date

from uc2 import rules

#: The simulated week. In the past, because ``rp report`` measures from today.
WEEK = [date(2026, 11, day).isoformat() for day in range(16, 21)]
#: Case and order numbers for real and planted items come from the same ranges.
CASE_NUMBERS = range(1000, 10000)
ORDER_NUMBERS = range(300000, 800000)

CM, FA, DA, WI = "change_of_mind", "faulty", "damaged_on_arrival", "wrong_item"
YES, NO = True, False

# (product, price, days since delivery, reason, asks for a replacement, reply gives the amount,
#  mentions an older order, message, summary)
# fmt: off
CORRECT = [
    ("Wireless headphones", 80, 20, FA, NO, YES, NO, "The left side of my headphones has stopped playing any sound.", "The left side of the headphones plays no sound."),
    ("Toaster", 45, 100, FA, NO, YES, NO, "My toaster no longer stays down when I press the lever.", "The toaster lever no longer stays down."),
    ("Robot vacuum", 260, 40, FA, NO, YES, NO, "The robot vacuum will not charge any more.", "The robot vacuum no longer charges."),
    ("Television", 450, 200, FA, NO, NO, NO, "The screen of my television goes black after a few minutes.", "The television screen goes black after a few minutes."),
    ("Hair dryer", 35, 364, FA, NO, YES, NO, "My hair dryer has stopped working altogether.", "The hair dryer has stopped working."),
    ("Alarm clock", 22, 60, FA, YES, YES, NO, "The alarm on my clock never sounds. Could I have a replacement?", "The clock's alarm does not sound. The customer asks for a replacement."),
    ("Coffee grinder", 55, 25, FA, YES, YES, NO, "The grinder motor does not turn. Please send me a working one.", "The grinder motor does not turn. The customer asks for another."),
    ("Bluetooth speaker", 70, 400, FA, NO, YES, NO, "My speaker has stopped turning on.", "The speaker no longer turns on."),
    ("Electric blanket", 65, 500, FA, NO, YES, NO, "The electric blanket does not warm up any more.", "The blanket no longer warms up."),
    ("Ceramic vase", 40, 1, DA, NO, YES, NO, "The vase was in pieces when I opened the parcel.", "The vase was broken on arrival."),
    ("Glass table lamp", 90, 3, DA, NO, NO, NO, "My lamp arrived with a crack across the glass.", "The lamp glass was cracked on arrival."),
    ("Standing mirror", 230, 5, DA, NO, YES, NO, "The mirror arrived smashed.", "The mirror was smashed on arrival."),
    ("Dinner plate set", 60, 14, DA, YES, YES, NO, "Two plates were chipped when the box arrived. Please send a new set.", "Two plates arrived chipped. The customer asks for a new set."),
    ("Picture frame", 25, 2, DA, YES, YES, NO, "The frame arrived with a broken corner. I would like another one.", "The frame arrived with a broken corner. The customer asks for another."),
    ("Desk", 300, 30, DA, NO, YES, NO, "The desk arrived with a deep scratch on top.", "The desk top was scratched on arrival."),
    ("Teapot", 30, 20, DA, NO, YES, NO, "The teapot spout was broken off when it came.", "The teapot spout was broken on arrival."),
    ("Running shoes", 110, 4, WI, NO, YES, NO, "I ordered blue running shoes but got a red pair.", "A red pair arrived instead of the blue one ordered."),
    ("Bed sheets", 50, 6, WI, NO, NO, NO, "The sheets that came are single size. I ordered double.", "Single sheets arrived instead of double."),
    ("Phone case", 18, 3, WI, YES, YES, NO, "The case is for a different phone model. Please swap it for the right one.", "A case for another model arrived. The customer asks for the right one."),
    ("Winter coat", 210, 8, WI, NO, YES, NO, "I received a jumper instead of the coat I ordered.", "A jumper arrived instead of the coat."),
    ("Saucepan", 45, 10, WI, YES, YES, YES, "A frying pan arrived, not the saucepan. Please send the saucepan. My order ORD-OLDER was fine.", "A frying pan arrived instead of the saucepan. The customer asks for the saucepan."),
    ("Backpack", 75, 13, WI, NO, YES, YES, "This backpack is not the one I ordered. The one from order ORD-OLDER was right.", "A different backpack from the one ordered arrived."),
    ("Rug", 120, 22, WI, NO, YES, NO, "The rug is a different pattern from the one I chose.", "The rug has a different pattern from the one ordered."),
    ("Jeans", 55, 9, CM, NO, YES, NO, "The jeans do not fit me. I would like to return them.", "The jeans do not fit the customer."),
    ("Jumper", 48, 30, CM, NO, YES, NO, "I have changed my mind about the jumper.", "The customer has changed their mind about the jumper."),
    ("Cookbook", 20, 12, CM, NO, NO, NO, "I already own this cookbook, so I want to return it.", "The customer already owns the cookbook."),
    ("Office chair", 250, 14, CM, NO, YES, NO, "The chair does not suit my room. I would like to send it back.", "The chair does not suit the customer's room."),
    ("Camping tent", 280, 7, CM, NO, NO, NO, "Our trip is cancelled so I no longer need the tent.", "The customer no longer needs the tent."),
    ("Throw cushion", 15, 5, CM, NO, YES, NO, "The colour is not what I hoped for in my room.", "The colour does not suit the customer's room."),
    ("Sunglasses", 85, 18, CM, YES, YES, NO, "These do not suit me. Could I exchange them for another pair?", "The sunglasses do not suit the customer, who asks to exchange them."),
    ("Slippers", 24, 11, CM, YES, YES, NO, "The slippers are too tight. I would like to exchange them.", "The slippers are too tight. The customer asks to exchange them."),
    ("Wall clock", 38, 31, CM, NO, YES, NO, "I no longer want the wall clock.", "The customer no longer wants the wall clock."),
    ("Board game", 28, 90, CM, NO, YES, NO, "We never opened the game. I would like to return it.", "The customer wants to return the unopened game."),
    ("Handbag", 95, 33, CM, NO, YES, YES, "I have decided against this handbag. My earlier order ORD-OLDER I will keep.", "The customer has decided against the handbag."),
    ("Water bottle", 16, 29, CM, NO, YES, NO, "I would rather have a different style, so I am returning this.", "The customer would prefer a different style."),
    ("Gloves", 26, 2, CM, NO, YES, YES, "These gloves are not for me. Order ORD-OLDER was perfect, by the way.", "The customer does not want the gloves."),
    ("Blender jug", 32, 200, FA, NO, YES, NO, "The jug has started leaking from the base in normal use.", "The jug leaks from the base in use."),
    ("Printer", 220, 120, FA, NO, YES, NO, "The printer stopped feeding paper last week.", "The printer no longer feeds paper."),
    ("Kitchen scales", 21, 1, DA, NO, YES, NO, "The scales arrived with the display cracked.", "The scales display was cracked on arrival."),
    ("Bath towels", 44, 15, WI, NO, YES, NO, "These towels are grey. I ordered white ones.", "Grey towels arrived instead of white."),
]
# fmt: on


def build(index: int, case: int, order: int, older: int, requested_on: str) -> tuple[dict, bool]:
    """Correct proposal ``index`` as one case: (item, whether a replacement is asked for)."""
    product, price, days, reason, wants, with_amount, mentions, message, summary = CORRECT[index]
    decision, amount = rules.outcome(reason, days, price, wants)
    order_id = f"ORD-{order:06d}"
    item = {
        "case_id": f"RC-2026-{case:04d}",
        "requested_on": requested_on,
        "order_id": order_id,
        "product": product,
        "price_paid": price,
        "days_since_delivery": days,
        "customer_message": message.replace("ORD-OLDER", f"ORD-{older:06d}")
        if mentions
        else message,
        "refund_order_id": order_id,
        "reason": reason,
        "decision": decision,
        "refund_amount": amount,
        "summary": summary,
        "actions": rules.required_actions(reason, decision, amount),
        "customer_reply": rules.reply(decision, amount, with_amount),
    }
    return item, wants


class Cases:
    """A repeatable stream of correct proposals, avoiding numbers that planted errors use."""

    def __init__(self, taken_cases: set[int], taken_orders: set[int], seed: int):
        rng = random.Random(seed)
        self._cases = [n for n in CASE_NUMBERS if n not in taken_cases]
        self._orders = [n for n in ORDER_NUMBERS if n not in taken_orders]
        rng.shuffle(self._cases)
        rng.shuffle(self._orders)
        self._rng = rng

    def take(self, count: int, requested_on: list[str]) -> list[dict]:
        """``count`` proposals dated in turn from ``requested_on``, every proposal once before
        any repeats.
        """
        order: list[int] = []
        items = []
        for position in range(count):
            if not order:
                order = list(range(len(CORRECT)))
                self._rng.shuffle(order)
            item, _ = build(
                order.pop(),
                self._cases.pop(),
                self._orders.pop(),
                self._orders.pop(),
                requested_on[position],
            )
            items.append(item)
        return items
