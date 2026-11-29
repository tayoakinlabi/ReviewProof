"""UC4's simulated live reviewers. **Their behaviour is assumed, not observed.**

ReviewProof's ``reword`` limits what a simulated edit to a correct proposal changes to the
reply, which the AI wrote. Each reviewer also keeps its own note of every decision, so that
what reached the kitchen can be checked against what the reviewer decided.
"""

import json

from reviewproof.simulator import CAREFUL, RUBBER_STAMP, SimulatedReviewer

#: The text the AI writes that a simulated edit may change.
AI_TEXT = "reply_to_client"
#: Each reviewer's assumed behaviour, and the hour their review starts.
PROFILES = {"r-401": (CAREFUL, 9), "r-402": (CAREFUL, 11), "r-403": (RUBBER_STAMP, 14)}


class KitchenReviewer(SimulatedReviewer):
    def __init__(self, *arguments, notes=None, **keywords):
        super().__init__(*arguments, reword=[AI_TEXT], **keywords)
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
