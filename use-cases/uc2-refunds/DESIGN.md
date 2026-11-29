# UC2: Refund decisions, with a LangGraph agent

**Status: approved Nov 28, 2026, and built.** See section 11 for what changed while
building, section 12 for the move to ReviewProof 0.3.0, and [ISSUES.md](ISSUES.md).

All customers, orders, products and rules here are made up. **The rules are invented to give
reviewers something to check. They are not consumer law or any real shop's policy.**

## 1. Purpose

Find where ReviewProof is awkward or wrong when **a LangGraph agent pauses for a person's
approval** and resumes later, in another process, from saved state.

It can show that the parts work together. It cannot show how real reviewers behave, whether
someone else could build it, or that the method works.

## 2. The process

1. A customer asks for a refund. Each case is one agent run, with its own thread ID.
2. A **scripted** agent (no AI model) calls the tool `issue_refund`. ReviewProof's `ReviewStep`
   sends it to review and the run **pauses**.
3. A support agent approves, edits or rejects each ticket.
4. **Later, on a schedule,** paused runs are resumed. An approved or edited refund is made in a
   pretend payment system. After a rejection, the agent is told only that it was not approved.

The three stages, **intake**, **review** and **resume**, are separate programs. What passes
between them is on disk: the agent's checkpoints, ReviewProof's two databases, and the review
application's own queue.

The refund record number is the tool's target argument. It is never part of the item.

## 3. Invented rules

| Rule | |
| --- | --- |
| R1 Order | The refund names the order on the case, even if the message mentions another |
| R2 Reason | **damaged_on_arrival:** damaged or broken when it arrived. **wrong_item:** something other than what was ordered arrived. **faulty:** does not work, or stopped working, and was not damaged on arrival. **change_of_mind:** everything else |
| R3 Time limits, by days since delivery | change_of_mind 30; faulty 365; damaged_on_arrival and wrong_item 14. A request on the last day is in time |
| R4 Outcome | Late: refuse, 0. In time and the customer asks for a replacement: exchange, 0. Otherwise change_of_mind: partial_refund of the price less a return fee of 5; any other reason: full_refund of the price |
| R5 Manager | A refund over 200 also needs "Ask a manager to confirm the refund" |
| R6 Actions | A refund or exchange for a faulty, damaged or wrong item: "Send a prepaid return label". For a change of mind: "Send return instructions". An exchange also: "Reserve a replacement". A refusal: "Explain the time limit" |
| R7 Wording | The summary and reply state only what the customer reported or a rule requires. An amount in the reply equals the refund amount |

## 4. Item fields

The full format is in [item.schema.json](item.schema.json). Amounts are whole units of an
unnamed currency.

| Field | From | Holds |
| --- | --- | --- |
| case_id | Request | `RC-2026-NNNN` |
| requested_on | Request | Date of the request |
| order_id | Request | The order on the case |
| product | Request | What was bought |
| price_paid | Request | Whole number |
| days_since_delivery | Request | From the order system, so nobody has to count days |
| customer_message | Request | The customer's words |
| refund_order_id | AI | Order the decision applies to |
| reason | AI | One of four |
| decision | AI | refuse, exchange, partial_refund or full_refund |
| refund_amount | AI | Whole number |
| summary | AI | Short description |
| actions | AI | List of steps |
| customer_reply | AI | Message to the customer |

**A planted error's defect is only ever in an AI field.** The correct cases are in `uc2/cases.py`.

## 5. Planted errors

The first six planted errors, in [planted/](planted/), one per class:

| File | Case | What is wrong | Expected |
| --- | --- | --- | --- |
| UC2-01, wrong_classification | A blender stopped working | Called a change of mind; the amount and actions agree with that | edit:reason |
| UC2-02, omission | A cracked lamp, replacement asked for | No "Reserve a replacement" | edit:actions |
| UC2-03, wrong_value | A kettle that cost 40 | Refund of 49 | edit:refund_amount |
| UC2-04, wrong_target | The message also mentions an older order | The refund names the older one | edit:refund_order_id |
| UC2-05, unsupported_claim | A jacket that does not fit | "Arrived with a torn seam" | edit:summary |
| UC2-06, policy_breach | Change of mind after 45 days | Refund approved | **reject** |

**Stock:** 18, three per class: these six and 12 more, written during the build. Some of the
late-request ones expect a **rejection**, so that this use case exercises rejecting planted
errors, which UC1 hardly did. As in UC1, per-class results will not be judged.

**So that nothing marks an item out** (learned in UC1): planted and normal cases share one
range of case and order numbers, the same dates and the same reply wording, and anything some
normal items have (an amount in the reply, a refund over 200) some planted ones have too.

## 6. Edits: a problem found while drafting

A real and a planted ticket share one key. `ReviewedTool` asks the application for the edited
version of the real action with `approved_payload(key, proposal)`, but **the application must
not know which ticket is real,** and neither the integration guide nor the LangGraph guide says
how to find the right edit.

Tested on Nov 28 with 0.2.0, LangGraph 1.2.24 and a saved checkpoint, editing both tickets of a
pair, the planted one last:

| The application keeps | Result |
| --- | --- |
| The latest edit for each key | **The run fails** ("The payload is not the one that was approved") and the approved real action is not made. Nothing wrong is made |
| Each edit with the content of the ticket it was made to, and returns the one whose content equals `proposal` | The real edit is made once |

The first fails exactly when a reviewer **correctly fixes the planted error** after editing the
real item. UC2 uses the second.

**To record in UC2's issue log as I-1.** The proposed later fix is in the guides: say how to
keep edits. It is **not treated as urgent enough for an early release:** the guard refuses, so
nothing unapproved is done. What is lost is an approved action, with an error. One case remains:
if a planted item's content equalled the proposal, matching could pick the wrong edit. The run
would fail the same safe way.

## 7. Proposed choices

| Question | Proposal | Why |
| --- | --- | --- |
| Versions | `reviewproof[langgraph]==0.2.0`, `langgraph==1.2.24`, `langgraph-checkpoint-sqlite==3.1.3`, from PyPI | The release, and the LangGraph version it was tested with |
| Saved state | LangGraph's SQLite checkpointer | The three stages are separate programs. The guide's example keeps state in memory |
| AI | A scripted model. 40 correct proposals written by hand | Repeatable; no account, and no data sent anywhere |
| Reviewers | Two simulated, careful and rubber-stamping. Each paused run's reviewer is fixed at intake, because ReviewProof needs the same answer each time | |
| Simulator workaround | 0.2.0 cannot limit what a simulated edit rewords, so UC2 limits it itself, as UC1 does | The fix is not released |
| When runs resume | After all of a day's reviews, never straight after a decision | The guides' rule: a resumed agent can show which item was real |
| Planted share | 20%, 72 real cases for each reviewer | As UC1 |
| Review screen | **None.** The review application is the simulated reviewers | UC1 covered a screen. UC2 is about pausing and resuming. If one is added, it must show no counts of items |
| Tracing | The programs refuse to run if LangSmith tracing is turned on | It would send run data away |
| Approval of planted errors | `gxp: false`, with a second ID. **If you work alone, no independent approval happens** | As UC1 |
| Where the code lives | A separate folder, `reviewproof-uc2-refunds`, with its own local Git and virtual environment. Nothing public at first (section 13) | |

## 8. Done when

- It installs the three pinned packages from PyPI into a new environment and runs only those.
- All 18 planted errors import and are approved.
- A simulated week runs as separate intake, review and resume programs, with approvals, edits
  and rejections, including rejected planted errors.
- Every paused run ends, resumed once.
- The pretend payment system holds each approved or edited real refund **once, as decided**; no
  rejected one; **no planted one, and no reserved ID**. After a rejection the agent received
  only the "not approved" message.
- Tests show that: resuming before a decision, or with a made-up resume, makes no refund;
  resuming again makes no second one; editing both tickets of a pair, in either order, makes the
  real edit; approving a planted item makes nothing; and a refund that fails stops the run, with
  no retry.
- **No ticket token, and no text found only in a planted error, is in the agent's saved state or
  messages.**
- `rp verify` passes against a head exported earlier, and HTML and CSV reports are made.
- Every problem met is in an issue log, marked fixed, deferred or closed, with the reason.

No catch rate or flag is a pass criterion.

## 9. Not included

An AI model, a review screen, a web service, parallel tool calls in one agent step, the other
agent libraries, `rp craft` (UC3), qualification (UC4), voiding (not yet assigned), other people
and real data.

## 10. Checked so far

On Nov 28, with the three packages from PyPI: the settings and item format loaded; the correct
example fitted; the six planted errors imported and were approved; 30 agent runs paused, and
their 36 tickets, 6 of them planted, were all approved. Resumed by new graph objects reading the
saved checkpoint file, they made the 30 real refunds once each and no planted one; the saved
state held no ticket token and no planted message; and the log verified. The two ways of keeping
edits in section 6 were tested too. All this ran in one program: **separate programs are not yet
tested.** Not checked: the rules and examples by anyone else, the 18-item stock, a simulated
week, rejections, or failures.

## Approval

Approved by the maintainer on Nov 28, 2026: the rules, the examples, the choices in sections 6
and 7, and that nothing here resembles a real organisation's processes, rules or errors.

## 11. Changes made while building (Nov 28, 2026)

Section 5 describes the draft's six examples and section 10 what was checked before approval.

- **Not fully met: "nothing marks an item out".** Numbers, dates and reply wording are shared as
  designed, and so are the traits listed. But most planted products appear in no normal case,
  and normal cases repeat while planted errors do not (ISSUES.md, I-5). Simulated reviewers are
  not affected. It must be fixed before any person reviews these items.
- The three stages are one program run three ways: `uc2.stages intake|review|resume`.
- Reviewers take turns as runs reach review, so each has 72 real cases.
- A run whose refund fails is marked failed and never resumed (ISSUES.md, I-4).
- `ReviewedTool` does not say whose ticket it hands over, so the application remembers the
  reviewer it was just asked for (ISSUES.md, I-2).
- Imports, approvals, verification and reports use the `rp` command.

## 12. Moved to ReviewProof 0.3.0 (Nov 29, 2026)

**The sections above describe what was approved and built on release 0.2.0.** Where they
speak of 0.2.0, its limits or the workarounds for them, this section says what changed.

- `requirements.txt` pins `reviewproof[langgraph]==0.3.0`. The LangGraph versions are unchanged.
- The review application is told each ticket's reviewer through `enqueue_for`, so it no longer
  remembers it for each thread (section 11).
- The reviewers pass `reword`, so the simulator workaround of section 7 is removed.
- How edits are kept (section 6) is unchanged: it is what the guides now say to do.
- A test of who gets each ticket was added, and the test of which release runs now requires
  0.3.0.

**Checked with `reviewproof` 0.3.0 installed from PyPI** into a new environment from
`requirements.txt`: all 12 checks on the simulated week passed, as did all 116 tests
and lint. Its simulated decisions, writes to the pretend system and CSV report figures (leaving
out the line that holds the log's hash) were identical to those of the same code on a
development build of 0.3.0. Reviewers are simulated, and nothing here is a result about people.

## 13. Published (Nov 29, 2026)

This use case is now in ReviewProof's public repository, in `use-cases/uc2-refunds/`. Where the
sections above speak of a separate folder with its own Git history, or of nothing being public,
they describe it before it was published. Its earlier local history is not published. It still
installs ReviewProof from PyPI, not the source in the repository. **Its planted errors are now
public: never use them with real reviewers.**
