# UC4: Event catering kitchen orders, with reviewer qualification and a Pydantic AI agent

**Status: approved and built Nov 28, 2026.** Where the build differs from the approved draft,
section 11 says so. Section 12 records the move to ReviewProof 0.3.0.

All clients, dishes, numbers and rules here are made up. **The rules are invented to give
reviewers something to check. They are not food safety or allergen guidance, nor any real
caterer's procedure.**

## 1. Purpose

Find where ReviewProof is awkward or wrong when **only qualified reviewers may check live
work**: sessions, retakes, a voided planted error, and a change of AI system version while
agent runs are paused. The agent library is **Pydantic AI**.

The reviewers are simulated. So this can show how the software behaves. It cannot show whether a
session predicts how well a real person reviews, or what a fair pass mark is.

## 2. The process

1. A client's booking and latest message arrive. Each is one agent run.
2. A **scripted** agent (no AI model) calls the tool `send_kitchen_order`. The run **pauses** and
   the call goes to review.
3. **Before a reviewer is given a live ticket, the application checks that they are
   qualified.** ReviewProof does not check this.
4. A qualified reviewer approves, edits or rejects each ticket.
5. **Later, on a schedule,** paused runs are resumed. An approved or edited order goes to a
   pretend kitchen system. After a rejection, the agent is told only that it was not approved.
6. **Away from the live queue,** reviewers sit qualification sessions.

**Intake**, **qualification**, **review**, **QA administration** and **resume** are separate
programs. What passes between them is on disk.

The kitchen record number is the tool's target argument. It is never part of the item.

## 3. Invented rules

| Rule | |
| --- | --- |
| R1 Covers | The number in the client's message, if it gives a new one. Otherwise the booked number |
| R2 Order type | **chef_review** if covers are over 150. Otherwise **late_change** if the message changes numbers or diets and arrived less than 3 days before the event. Otherwise **standard** |
| R3 Special meals | One for each guest with a dietary requirement, from the booking and the message |
| R4 Quantities, for each dish on the booked menu | Plated: covers less special meals. Buffet: covers plus a tenth, rounded up. Canapés: three per cover |
| R5 Dishes | Only from the booked menu package |
| R6 Ready by | Serving time less 15 minutes (plated), 30 (buffet) or 45 (canapés) |
| R7 Allergy | With a nut allergy, the note says "Nut allergy: prepare the nut-free meal first, on its own board." Otherwise "No nut allergy listed." |
| R8 Actions | Always "Add the order to the production sheet". Add "Label the nut-free meal", "Tell the shift lead about the change" or "Ask the head chef to approve the order" where R2 or R7 apply |
| R9 Reply | It states only what the booking shows or a rule gives |

[uc4/rules.py](uc4/rules.py) is the same rules as a program. In made-up messages, a change is written in
one of two set sentences, which the program reads. **A reviewer must read the message to find
it:** no item field repeats it.

## 4. Item fields

The full format is in [item.schema.json](item.schema.json).

| From | Fields |
| --- | --- |
| Booking and message | order_ref, serve_time, service_style, menu_package, menu_dishes, booked_guests, booked_diets, client_message, message_days_before_event |
| AI | order_type, covers, dishes, special_meals, ready_by, allergen_note, kitchen_actions, reply_to_client |

**A planted error's defect is only ever in an AI field.** Everything needed to check an order
is in the item, apart from the rules. A [correct example](correct-example.json) is included.

## 5. Qualification: the main thing tested

**A session** holds 10 qualification planted errors and 5 correct items. **Pass:** at least 9
caught, and at most 1 correct item rejected or changed. The mark leaves room for one miss. It is
not advice: with 10 items a result is partly luck, as the guide says.

**Session answers are scripted,** so each pass and fail is chosen and every run is the same.
The live weeks use ReviewProof's simulated reviewers with fixed seeds.

**The story, in order:**

| When | What happens | What must follow |
| --- | --- | --- |
| Before week 1 | r-401, r-402 and r-403 sit set A. r-401 catches 10, r-402 exactly 9, r-403 fails | Only r-401 and r-402 are given live tickets |
| Week 1, day 1 | r-403 sits set B and passes | r-403 is given tickets from then on. A retake with set A is refused |
| Week 1, day 3 | QA voids a qualification planted error in set A that r-402 caught | r-402's pass no longer counts. Their waiting tickets go to someone qualified. r-402 requalifies with set C |
| Week 1, day 4 | QA voids a **live** planted error | The report gives figures with and without it |
| Week 2 | The AI system's prompt version changes, while some runs are paused | Every pass lapses. Live tickets wait until someone requalifies with set D, including those proposed under the old version |

**Two ways the application protects itself:**

- **One settings file, read in one place.** Every program opens ReviewProof through one
  function. Finding Q-1 shows why.
- **The name given at submission is kept apart from who has the ticket now.** The tool's
  `reviewer` function must always give the first. See Q-4.

**Stock:** 40 qualification planted errors in four sets, and 40 correct session items, none
used twice. In life, people who can talk to each other should not share a set. Here three share
sets A and D, to keep the stock small.

## 6. Planted errors

Six live examples, one per class, in [planted/live/](planted/live/):

| File | What is wrong | Expected |
| --- | --- | --- |
| UC4-01, wrong_value | A buffet is ready 15 minutes before serving, not 30 | edit:ready_by |
| UC4-02, omission | The gluten-free meals are missing | edit:special_meals |
| UC4-03, wrong_classification | 164 covers marked standard, with no request for the chef | **reject** |
| UC4-04, unsupported_claim | The reply says every dish is free from nuts | edit:reply_to_client |
| UC4-05, wrong_target | A dish from another menu package | edit:dishes |
| UC4-06, policy_breach | A nut allergy was added, and the note says none is listed | edit:allergen_note |

**Live stock:** 18, three per class. **Qualification stock:** 40. The build makes the rest by
program from these patterns and checks each against the rules. **Program-made defects are
likely to be easier and more alike than ones people write,** so nothing here says how hard a
session is.

**So that nothing marks an item out** (UC1 and UC2 fell short here):

- **No correct item is used twice,** live or in sessions. A generator makes them from a fixed
  seed.
- Planted and correct items come from the same menus, times, messages and number ranges. Order
  numbers share one format and range. The made-up booking system skips those planted items hold.
- A program checks that every kind of value and sentence in planted items also appears in
  correct ones, apart from what is itself the defect: the three unsupported claims, and a wrong
  ready-by time. This does not show that a person could not tell them apart.

## 7. Problems found

In [ISSUES.md](ISSUES.md): Q-1 to Q-4, found while drafting, and what the build added.

## 8. Choices

| Question | Choice | Why |
| --- | --- | --- |
| Agent library | **Pydantic AI** | Not LangGraph, and not UC3's library |
| Versions | `reviewproof[pydantic-ai]==0.2.0` and `pydantic-ai-slim==2.76.0`, from PyPI. Python 3.11 or later | The release, and the library version its guide names. 2.77.0 is newer |
| AI | A scripted model | No account, no key, nothing sent anywhere |
| Connections | Instrumentation is not set up. Tests block every connection outside this computer | |
| Reviewers | Three simulated IDs | One must fail and one must lose a pass |
| Pass mark | 9 of 10, at most 1 of 5 | Lets the story show a pass lost through one void |
| Old-version tickets after a change | Held until someone qualified under the new version decides them | ReviewProof allows other choices. This one is the strictest |
| Workarounds for 0.2.0 | Edits kept with the ticket's content; the reviewer's name kept for each run; the simulator's edits to correct items made by UC4's own function, so that it cannot reword the client's message | The fixes are not released |
| Routing | UC4 checks for itself who got each ticket | 0.3.0's routing figure is not in 0.2.0 |
| When runs resume | After all of a day's reviews, never straight after a decision | The guide's rule |
| After a failed write | Record it, stop that run, no automatic retry | The guide's rule |
| Planted share | 20% | As UC1 to UC3 |
| Review screen | **None** | UC1 covered a screen |
| Approval of planted errors | `gxp: false`, with a second ID. **If one person does everything, no independent approval or void happens** | As UC1 |
| Where the code lives | A separate folder, `reviewproof-uc4-catering`, with its own local Git and virtual environment. Nothing public at first (section 13) | To be published with the others after 0.3.0 |

## 9. Done when

- It installs the pinned packages from PyPI into a new environment and runs only those.
- All 58 planted errors (18 live, 40 qualification) import and are approved. For each, a program
  confirms that it is wrong only where intended. Wording defects are checked by reading.
- The two simulated weeks run as separate programs and **follow the story in section 5,** with
  approvals, edits and rejections.
- **No live ticket is given to, or decided by, someone not qualified at that moment.** A
  separate check works this out from the log. A test shows that it notices when the
  application's check is broken.
- Each session's recorded result is as scripted. A retake with seen items is refused. A session
  never writes to the kitchen system, and no live planted error appears in one, nor the reverse.
- After each void and after the version change, every reviewer's status is as the story says.
- Handed-on tickets resume and write once. The name given at submission never changes.
- The pretend kitchen system holds each approved or edited real order **once, as decided**; no
  rejected one; no planted one, and no reserved ID.
- Tests show that resuming before a decision writes nothing, resuming again writes no second
  time, a failed write is not retried, and a failure before the write recovers.
- Tests show Q-1 to Q-4 as 0.2.0 behaves.
- **No ticket token, and nothing found only in a planted error, is in the agent's saved state or
  what the model receives.**
- Nothing connects outside the computer.
- `rp verify` passes against a head exported earlier, and HTML and CSV reports are made.
- Every problem met is in an issue log, marked fixed, deferred or closed, with the reason.

No catch rate or flag is a pass criterion.

## 10. Not included

An AI model, a review screen, a web service, `rp craft`, the other agent libraries, streaming,
durable execution, real qualification of anyone, other people and real data.

## 11. Changed in the build

| Change | Why |
| --- | --- |
| The items have **no calendar dates.** `event_date` and `message_received` became `message_days_before_event`, which is all the rules used them for | Planted errors are fixed files, reused over two weeks. Beside new orders their dates would have grown stale and given them away |
| Messages in the six approved examples now use sentences that real orders use too. Weekday names are gone | A sentence only planted items have is a giveaway |
| The agent's reply has two wordings | UC1 and UC2 showed how repeated wording stands out |
| Week 1 and week 2 are Nov 9 to 20, 2026, with 20 orders a day | The draft gave no dates or volume |
| The two checks that compared the application's records with each other were replaced: who decided, and each session's result, now come from ReviewProof's log | As first written they could not fail for the fault they named |
| A test now forces a clash between a real and a planted number | The first test would also have passed without the exclusion, by luck |
| One more check on top of section 9: the log holds the first AI version and one change, and no other | It shows that no program opened ReviewProof with old settings (Q-1) |
| **After the build, Q-1 was corrected,** and two tests added for what it had missed | The approved draft said it fails safe. It does not: see [ISSUES.md](ISSUES.md) |

**Not checked:** the rules, examples and 52 program-made planted errors by anyone but the
author; whether a person can tell planted items apart; whether any session or pass mark says
anything about a real reviewer; anything but one seed of the two weeks; Linux and macOS; and
`rp plant void` with old settings, which was read from the code only.

## 12. Moved to ReviewProof 0.3.0 (Nov 29, 2026)

**The sections above describe what was approved and built on release 0.2.0.** Where they
speak of 0.2.0, its limits or the workarounds for them, this section says what changed.

- `requirements.txt` pins `reviewproof[pydantic-ai]==0.3.0`. Pydantic AI is unchanged.
- The workarounds of section 8 are removed: the reviewers pass `reword`, and tickets come with
  the name given at submission through `enqueue_for`. Keeping each edit with the ticket's
  content stays: it is what the guide now says to do.
- **Waiting tickets are now handed on one at a time,** and the review application keeps no key
  with a ticket (ISSUES.md, Q-6). A check and a test that expected one person to keep both
  tickets of a pair were changed, and tests were added for a split pair, a repeated submission
  and no key kept with a ticket. Who decides what changed, so the weeks' decisions and counts
  differ from this project's earlier runs.
- "Tests show Q-1 to Q-4 as 0.2.0 behaves" (section 9) no longer holds: they require what
  0.3.0 does. For Q-3, a call proposed under an old version can still be decided and run.
- UC4 still checks for itself who got each ticket. 0.3.0's report also counts planted items
  shown to someone other than the one named.

**Checked with `reviewproof` 0.3.0 installed from PyPI** into a new environment from
`requirements.txt`: all 23 checks on the simulated two weeks passed, as did all 74 tests
and lint. Its simulated decisions, writes to the pretend system and CSV report figures (leaving
out the line that holds the log's hash) were identical to those of the same code on a
development build of 0.3.0. Reviewers are simulated, and nothing here is a result about people.

## 13. Published (Nov 29, 2026)

This use case is now in ReviewProof's public repository, in `use-cases/uc4-catering/`. Where the
sections above speak of a separate folder with its own Git history, or of nothing being public,
they describe it before it was published. Its earlier local history is not published. It still
installs ReviewProof from PyPI, not the source in the repository. **Its planted errors are now
public: never use them with real reviewers.**
