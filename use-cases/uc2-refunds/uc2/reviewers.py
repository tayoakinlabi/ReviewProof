"""UC2's simulated reviewers. **Their behaviour is assumed, not observed.**

ReviewProof's ``reword`` limits what a simulated edit to a correct proposal changes to the
text the AI wrote. Each reviewer also keeps its own note of every decision, so that what was
carried out can be checked against what the reviewer decided.
"""

import json

from reviewproof.simulator import SimulatedReviewer

#: The text fields the AI writes. The request's own fields must never be edited.
AI_TEXT = ("summary", "customer_reply")
REQUEST_FIELDS = (
    "case_id",
    "requested_on",
    "order_id",
    "product",
    "price_paid",
    "days_since_delivery",
    "customer_message",
)


class RefundReviewer(SimulatedReviewer):
    """A simulated reviewer whose edits to a correct proposal change only text the AI wrote,
    and which keeps its own note of every decision.
    """

    def __init__(self, *arguments, notes=None, **keywords):
        super().__init__(*arguments, reword=AI_TEXT, **keywords)
        self._notes = notes

    def judge(self, payload, position=0):
        decision, final = super().judge(payload, position)
        if self._notes is not None:
            entry = {
                "reviewer": self.reviewer_id,
                "decision": decision.value,
                "shown": dict(payload),
                "final": final,
            }
            with self._notes.open("a", encoding="utf-8", newline="\n") as file:
                file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return decision, final
