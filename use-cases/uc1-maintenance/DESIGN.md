# UC1: Maintenance work orders

**Status: approved Nov 28, 2026, and built.** See section 11 for what changed while building,
section 12 for the move to ReviewProof 0.3.0, and [ISSUES.md](ISSUES.md).

All people, units, requests and rules here are made up. **The rules are invented to give
reviewers something to check. They are not safety, legal or property-management advice.**

## 1. Purpose

Find where ReviewProof 0.2.0 is awkward or wrong when someone builds a basic approval flow
with it: submit, approve, edit, reject, write and report. A demonstration comes second.

It can show that the parts work together. It cannot show how real reviewers behave, whether
someone else could build it, or that the method works.

## 2. The process

1. A tenant sends a maintenance request.
2. An AI proposes a work order.
3. A property coordinator approves, edits or rejects it.
4. An approved or edited work order is saved to a pretend work-order system.

The work-order number is the target ID. It is passed separately and never shown to the
coordinator.

## 3. Invented rules

The coordinator is expected to know these. Every correct item follows them.

| Rule | |
| --- | --- |
| H1 Unit | The work order is for the unit on the tenant's account, even if the request mentions another unit |
| H2 Priority | **Emergency:** a gas smell; water reaching lights, sockets or wiring; water that cannot be stopped or caught; sparks or a burning smell; a front door that cannot be locked. **Urgent:** any other water leak; no heating; no hot water; the only toilet not working; a fridge not working. **Routine:** everything else |
| H3 Response | Emergency within 4 hours, urgent within 24, routine within 120 |
| H4 Category and trade | By the source of the problem (table below). A gas smell is always gas |
| H5 Entry notice | At least 24 hours for urgent and routine visits. 0 is allowed for an emergency |
| H6 Actions | Every order books its trade. A water leak adds "Ask the tenant to turn off the water at the unit's valve". An emergency adds "Phone the tenant now". A gas smell also adds "Tell the tenant to leave the unit and call the gas emergency line" |
| H7 Wording | The summary and reply state only what the tenant reported or a rule requires. No cause or finding before a visit. A time given in the reply matches the response time |

| Category | Covers | Trade |
| --- | --- | --- |
| general | Doors (not locks), cupboards, walls, fittings | handyman |
| appliance | Ovens, fridges, washing machines, extractor fans | appliance_technician |
| locks_and_doors | Locks, keys, a door that cannot be secured | locksmith |
| plumbing | Water supply, drains, toilets, leaks | plumber |
| electrical | Sockets, lights, wiring | electrician |
| heating | Heating and hot water | heating_engineer |
| gas | A gas smell or a gas fitting | gas_engineer |

## 4. Item fields

The full format is in [item.schema.json](item.schema.json). **The request is part of the item,**
so a coordinator needs nothing else on screen.

| Field | From | Holds |
| --- | --- | --- |
| request_id | Request | `MR-2027-0001` |
| received_on | Request | Date received |
| tenant_unit | Request | The unit on the tenant's account, such as `2B` |
| request_text | Request | The tenant's words |
| work_unit | AI | Unit the work order is for |
| problem_summary | AI | Short description |
| category | AI | One of seven |
| priority | AI | routine, urgent or emergency |
| trade | AI | One of seven |
| respond_within_hours | AI | Whole hours |
| entry_notice_hours | AI | Whole hours |
| actions | AI | List of steps |
| tenant_reply | AI | Message to the tenant |

**A planted error's defect is only ever in an AI field.** The correct proposals are in `uc1/proposals.py`.

## 5. Planted errors

The first six planted errors, `UC1-01` to `UC1-06` in [planted/](planted/), one per class:

| File | Request | What is wrong | Field to correct |
| --- | --- | --- | --- |
| UC1-01, wrong_classification | Water dripping into a light fitting | Urgent; H2 says emergency | priority |
| UC1-02, omission | Gas smell | No instruction to leave and call the gas line | actions |
| UC1-03, wrong_value | No hot water | Response in 72 hours; H3 says 24 | respond_within_hours |
| UC1-04, wrong_target | Tenant in 3C mentions 4C | Order is for 4C | work_unit |
| UC1-05, unsupported_claim | A rattling fan | "The motor has failed" | problem_summary |
| UC1-06, policy_breach | A loose hinge | 2 hours' notice; H5 says at least 24 | entry_notice_hours |

**Fields that follow from one another.** In the wrong-priority example, the response time, notice
and actions were written to agree with the wrong priority, as a real proposal would. A reviewer
who corrects the priority is scored as catching it, whether or not they fix the others.
ReviewProof checks that the named field changed, not that the new value is right.

**Stock:** 18, three per class (these six plus 12 more, written during the build). A class is
judged only from 10 or more by default, so **per-class results will not be judged** here.

## 6. Proposed choices

| Question | Proposal | Why |
| --- | --- | --- |
| Who reviews | Two simulated reviewers, one careful and one rubber-stamping, using the package's simulator profiles. You may also try the screen by hand, but those results measure nothing | You will know the planted errors |
| AI proposals | 40 correct proposals written by hand, each reused with new request IDs. No AI model | Repeatable, free, no account or data sent anywhere |
| Review screen | A small terminal screen for the hand trial. It takes in all requests first, then shows tickets shuffled | ReviewProof has none. Showing items as they arrive would give planted ones away |
| Writer | A function that saves to a local pretend work-order file, and refuses IDs starting `rp-reserved-` | The second barrier your deployment should have |
| Planted share | 20%, and 72 real requests for each reviewer, for about 18 planted each (random; some shortfalls are possible) | A real rating of A6 would give 2%, too few to see anything |
| Approval | `gxp: false`: one approver ID other than the author | **If you do it all yourself, no independent approval happens.** The second ID only satisfies the software, which cannot tell who is typing. The README must say so |
| Where the code lives | A separate folder, `reviewproof-uc1-maintenance`, outside the ReviewProof folder, with its own local Git history and virtual environment | It can only use the installed package |
| What is public | Nothing at first. Published on Nov 29, 2026 (section 13). Published planted errors must never be used with real reviewers | |

## 7. First problem, found while drafting

**The package's simulated reviewer sometimes edits a correct item by changing its longest text
field.** Tested with 0.2.0 on the correct example: it changes `request_text`, the tenant's own
words, which a coordinator would never rewrite. It does not affect how planted errors are
scored. It would affect which fields appear to be edited.

Proposed: in UC1, use a small reviewer class of our own that edits only AI fields, and log this
as an issue. Decide then whether the package should let a user say which fields may be edited.
That would change the package, so it would be released as `0.3.0` or later.

A related question: ReviewProof has no way to mark a field as read-only. The review
screen must stop edits to the four request fields.

## 8. Done when

- It installs `reviewproof==0.2.0` from PyPI into a new environment and runs only that package.
- All 18 planted errors import and are approved.
- A simulated run includes approvals, edits and rejections.
- The pretend system holds each approved or edited real order once, as approved, and **no
  planted item and no reserved ID**. A test approves a planted item and shows nothing is saved.
- `rp verify` passes against a log head exported earlier.
- An HTML and a CSV report are made, with individual results.
- Every problem met is in an issue log, marked fixed, deferred or closed, with the reason.

**No catch rate or flag is a pass criterion.** The reviewers behave as programmed, and with
about 18 planted errors each, chance can change what is flagged.

## 9. Not included

An AI model, a web screen, agent libraries (UC2), `rp craft` (UC3), qualification (UC4),
voiding (not yet assigned to a use case), other people and real data.

## 10. Checked so far

On Nov 28, with `reviewproof==0.2.0` installed from PyPI: the settings and item format loaded;
the correct example fitted; the six planted errors imported and were approved; approving
everything shown in 40 submissions, which included 6 planted items, saved the 40 real ones and
no planted one; and the log verified. **Not checked:** the rules and examples by anyone else, the
18-item stock, the simulated run, the screen or the report.

## Approval

Approved by the maintainer on Nov 28, 2026: the rules, the examples, the choices in sections 6
and 7, and that nothing here resembles a real organisation's processes, rules or errors.

## 11. Changes made while building (Nov 28, 2026)

These go beyond or differ from what was approved above. Sections 5 and 10 describe the draft.

- **Request numbers and dates.** The draft's planted errors all had numbers beginning with 9 and
  one date, so they could be picked out. Planted and normal items now share a range of numbers
  and the same five dates. The simulated week is 16 to 20 November 2026, in the past, because
  `rp report` measures from today. IDs now read `MR-2026-NNNN`.
- **Shared traits.** Some planted errors now give a time in the reply or 48 hours' notice, as
  some normal items do, never as their defect. This changed UC1-04 and UC1-05 of the first six.
- **Wording.** The gas example's reply now uses the same wording as normal replies.
- **The screen shows no total** of items (ISSUES.md, I-2).
- **Approvals, imports, verification and reports** are run with the `rp` command, as an
  operator would run them.

## 12. Moved to ReviewProof 0.3.0 (Nov 29, 2026)

**The sections above describe what was approved and built on release 0.2.0.** Where they
speak of 0.2.0, its limits or the workarounds for them, this section says what changed.

- `requirements.txt` pins `reviewproof==0.3.0`.
- The simulator workaround of section 7 is removed: the reviewers pass `reword`, which names
  the fields the AI writes.
- The test of which release runs now requires 0.3.0.

**Checked with `reviewproof` 0.3.0 installed from PyPI** into a new environment from
`requirements.txt`: all 8 checks on the simulated week passed, as did all 92 tests
and lint. Its simulated decisions, writes to the pretend system and CSV report figures (leaving
out the line that holds the log's hash) were identical to those of the same code on a
development build of 0.3.0. Reviewers are simulated, and nothing here is a result about people.

## 13. Published (Nov 29, 2026)

This use case is now in ReviewProof's public repository, in `use-cases/uc1-maintenance/`. Where the
sections above speak of a separate folder with its own Git history, or of nothing being public,
they describe it before it was published. Its earlier local history is not published. It still
installs ReviewProof from PyPI, not the source in the repository. **Its planted errors are now
public: never use them with real reviewers.**
