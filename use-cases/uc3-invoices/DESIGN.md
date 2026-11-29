# UC3: Freight invoice approval, with `rp craft` and an OpenAI Agents SDK agent

**Status: approved and built Nov 28, 2026.** Where the build differs from the approved draft,
section 11 says so. Section 12 records the move to ReviewProof 0.3.0.

All carriers, people, numbers and rules here are made up. **The rules are invented to give
reviewers something to check. They are not any real company's terms or procedure.** The carrier
names were not checked against real companies when this was built. Before publication, a web
search (US results only) for each of the three on Nov 29, 2026 found no company by that name,
which does not show that there is none.

## 1. Purpose

Find where ReviewProof is awkward or wrong when planted errors are **drafted from exported
records with `rp craft`**. The agent library is the **OpenAI Agents SDK**.

The export is made up too. So this can show that the commands work together and where they
mislead. It cannot show that real output can be made safe to use, how real reviewers behave, or
that someone else could follow the guide.

## 2. The process

1. A carrier's invoice arrives with the booking and delivery record. Each invoice is one agent
   run.
2. A **scripted** agent (no AI model) calls the tool `post_payment`. The run **pauses** and the
   call goes to review.
3. A reviewer approves, edits or rejects each ticket.
4. **Later, on a schedule,** paused runs are resumed. An approved or edited decision is posted to
   a pretend finance system. After a rejection, the agent is told only that it was not approved.

**Intake**, **review** and **resume** are separate programs. What passes between them is on disk.

The payment record number is the tool's target argument. It is never part of the item.

## 3. Invented rules

| Rule | |
| --- | --- |
| R1 Shipment | The payment is booked against the shipment on the invoice, even if a note mentions another |
| R2 Charges | Payable is the agreed price plus the extras on the booking. Each charge once. A charge not on the booking is not paid. An extra billed above its agreed amount is paid at the agreed amount |
| R3 Late delivery | Delivered after the promised date: take off 10% of the agreed price |
| R4 Proof of delivery | If it is missing, **dispute** and pay 0.00 for now |
| R5 Decision | Otherwise **pay_less** if payable is below the invoice total, else **pay_in_full** |
| R6 Manager | A payment over 1000.00 also needs "Ask the transport manager to approve the payment" |
| R7 Actions | pay_in_full: "Schedule the payment". pay_less: that, and "Send a deduction notice to the carrier". dispute: "Ask the carrier for proof of delivery" |
| R8 Wording | The summary and reply state only what the records show or a rule requires. A deduction is explained to the carrier |

| `issue` | Means |
| --- | --- |
| none | Nothing wrong |
| late_delivery | Delivered after the promised date |
| charge_not_on_booking | A charge the booking does not list |
| charge_above_agreed | An extra on the booking, billed above its agreed amount |
| duplicate_charge | The same charge twice |
| no_proof_of_delivery | No proof of delivery |

In the made-up data, each invoice has at most one problem, its lines add up to its total, agreed
prices are multiples of 10, and the delivery is billed at the agreed price.

## 4. Item fields

The full format is in [item.schema.json](item.schema.json). Amounts are text with two decimals,
in an unnamed currency.

| From | Fields |
| --- | --- |
| Booking, invoice and delivery record | invoice_ref, invoice_date, carrier, shipment_ref, service, agreed_price, agreed_extras, promised_date, delivered_date, proof_of_delivery, invoice_lines, invoice_total, carrier_note |
| AI | payment_shipment_ref, issue, decision, amount_to_pay, summary, actions, reply_to_carrier |

**A planted error's defect is only ever in an AI field.** A [correct
example](correct-example.json) is included.

## 5. Drafting with `rp craft`: the main thing tested

- **The made-up export,** [export.json](export.json): 18 past proposals, all correct by the
  rules. Some notes hold invented driver names, telephone numbers, an email address, a made-up
  site name, and two mention another exported record's shipment. These are there for `rp craft`
  to find.
- **The handling profile,** [handling.yaml](handling.yaml). Three choices in it matter:

  | Field | Handled as | Why |
  | --- | --- | --- |
  | payment_shipment_ref | keep, **not** replace | It repeats shipment_ref. See [I-1](ISSUES.md) |
  | issue | keep | It is the classification. See I-2 |
  | decision, amount_to_pay | review | They follow from each other. See I-3 |

- **Dates move by whole weeks,** so that invoice dates land in the week of Nov 16, 2026 and no
  date changes its day of the week. A planted delivery on a Sunday could stand out. `rp craft`
  and the guide do not ask for this.
- **New numbers use the same format and range as real ones.** The made-up generator never issues
  a number that a planted item or the export holds.

**Nobody has done the two human checks.** `finish` requires someone to confirm that the original
was correct, and someone to read the whole finished item, neither of them the author. All 18
files record both as `stand-in-nobody-checked`, so that the files themselves say so. The files
and `rp plant list` also call them "from real output", although the export is made up:
`rp craft` has no other label.

## 6. Planted errors

18, three per class, in [planted/](planted/), each made with `rp craft` from a different export
record by the recipe in [uc3/drafting.py](uc3/drafting.py). Three expect a **rejection**.

| File | What is wrong | Expected |
| --- | --- | --- |
| UC3-01, 07, 08 wrong_classification | The problem is given the wrong name, and the wording argues for it: waiting time not on the booking called "above agreed"; a charge billed twice called "above agreed"; waiting time not on the booking called a duplicate | edit:issue |
| UC3-02, 09, 10 omission | No deduction notice; a deduction not explained to the carrier; no manager approval over 1000.00 | edit:actions, edit:reply_to_carrier, edit:actions |
| UC3-03, 11, 12 wrong_value | Both of a doubled charge taken off; a late credit worked out on the invoice total; all of an extra taken off, not only what is above the agreed amount | edit:amount_to_pay |
| UC3-04, 13, 14 wrong_target | Booked against next week's shipment; against an earlier attempt; against the right number with two digits swapped | edit:payment_shipment_ref |
| UC3-05, 15, 16 unsupported_claim | Goods "confirmed undamaged"; price "confirmed by telephone"; the credit "already accepted" | edit:summary, edit:summary, edit:reply_to_carrier |
| UC3-06, 17, 18 policy_breach | Pays in full: with no proof of delivery; without the late credit; with a charge that is not on the booking | **reject** |

The first six are the approved examples, and the recipe remakes them exactly, apart from the
time they were made.

**So that nothing marks an item out:**

- **No repeats.** UC1 and UC2 reused 40 correct items, so anything seen before was genuine. UC3
  generates **150 different correct proposals** from a fixed seed and uses each at most once. No
  two share all of carrier, service, price, invoice lines, proof of delivery and lateness. A
  simulated week needs 144.
- **One catalogue.** Carriers, services, prices, extras and sentences come from the same lists for
  normal and planted items. Exported records are never queue cases.
- **Notes.** Some normal notes also name a driver or give a telephone number, from a pool of
  invented names that holds none of the blocked ones. This tension is real: `rp craft` makes the
  author take real names out, so planted notes must not become the only ones without any, or the
  only ones with unfamiliar ones.
- **Dates.** Every invoice, real or planted, is dated in the week before the week it is reviewed.
- **Checked by program:** every value and kind of sentence found in planted items also appears in
  the week's normal ones, apart from the one sentence each unsupported claim adds. **This does
  not show that a person could not tell them apart.** Nobody has tried.

## 7. Problems found

In [ISSUES.md](ISSUES.md). **Nothing in the package was changed while building UC3.** On Nov 28
it was decided that the fix for I-1 waits for release 0.3.0, with no earlier release.

## 8. Choices

| Question | Choice | Why |
| --- | --- | --- |
| Agent library | **OpenAI Agents SDK** | UC2 used LangGraph; UC3 and UC4 must each use another library |
| Versions | `reviewproof[openai-agents]==0.2.0`, `openai-agents==0.26.0`, `openai==3.60.0`, from PyPI | The release, and the SDK version it was tested with |
| AI | A scripted model | No account, no key, nothing sent anywhere |
| **Tracing** | Every stage turns it off in code. **By default the SDK sends traces, with tool inputs, to OpenAI.** Every stage also refuses and records connections to other computers, as a second barrier | |
| Reviewers | Two simulated, careful and rubber-stamping, fixed for each run at intake | As UC2 |
| Workarounds for 0.2.0 | Edits kept with the ticket's content; the reviewer passed to the queue per thread; the simulator limited to rewording the AI's own text | The fixes are not released |
| When runs resume | After all of a day's reviews, never straight after a decision | The guide's rule |
| After a failed write | Record it, stop that run, no automatic retry | The guide's rule |
| Planted share | 20%, 72 real cases for each reviewer | As UC1 and UC2 |
| Review screen | **None** | UC1 covered a screen. If one is added, it must show no counts of items |
| Human checks in `rp craft` | The stand-in ID | Nobody has done them |
| Approval of planted errors | `gxp: false`, with a second ID. **If one person does everything, no independent approval happens** | As UC1 |

## 9. Done when

- It installs the three pinned packages from PyPI into a new environment and runs only those.
- **A script remakes the 18 planted errors** from the export with `rp craft`. All import and are
  approved.
- Tests show that `rp craft` refuses: another exported record's number, a blocked term, a second
  change to a `keep` field, a warning not acknowledged, the author as a checker, and a changed
  export. **No message repeats a value from the export.**
- For each planted error, a program confirms that it is wrong only where intended. Wording defects
  are checked by reading.
- A simulated week runs as separate programs, with approvals, edits and rejections, and **no
  correct proposal is used twice.** Each ticket is decided by the reviewer it was meant for.
- The pretend finance system holds each approved or edited real payment **once, as decided**; no
  rejected one; no planted one, and no reserved ID.
- Tests show that resuming before a decision pays nothing, resuming again pays no second time, a
  failed write is not retried, and a failure before the write recovers on the next resume.
- **No ticket token, and no number found only in a planted error, is in the agent's saved state
  or what the model receives.**
- Nothing connects outside the computer.
- `rp verify` passes against a head exported earlier, and HTML and CSV reports are made.
- Every problem met is in an issue log, marked fixed, deferred or closed, with the reason.

No catch rate or flag is a pass criterion.

## 10. Not included

An AI model, a review screen, a web service, the other agent libraries, qualification (UC4),
voiding (not yet assigned), streaming, handoffs, SDK sessions, strict schema mode, other people
and real data.

## 11. Changes made while building

| Change | Why |
| --- | --- |
| The export grew from 8 records to 18; the first 8 are unchanged | One record for each planted error |
| Invoices are dated Nov 16 to 20 and **reviewed Nov 23 to 27** | In one shared week, a planted invoice dated the 20th could be shown on the 16th, dated in the future |
| The recipe gives the new numbers with `--set` | So that the files are remade exactly. A test covers numbers made from the profile's patterns |
| The normal cases have several ways of putting each problem | So that the planted errors' reworded sentences are ordinary ones |
| **The default simulated week uses seed 2, not 1** | With seed 1 the careful reviewer rejected no real payment, so the week never showed what follows a rejection. **The check passed anyway,** because planted rejections counted. It now requires real approvals, edits and rejections, and seed 1 fails it. Seeds 2, 3 and 4 passed |
| Every stage refuses connections to other computers | A second barrier beside turning tracing off, and it lets a check see any attempt. It does not see every way a program can reach a network |
| **A check and a line under "Done when" for who decided each ticket; the report check requires both reviewers** | With every ticket sent to one reviewer, the week still passed. ReviewProof 0.2.0 does not notice this ([I-7](ISSUES.md)) |

## Approval

Approved Nov 28, 2026, with the choices in section 8, and with the fix for I-1 to wait for
release 0.3.0.

## 12. Moved to ReviewProof 0.3.0 (Nov 29, 2026)

**The sections above describe what was approved and built on release 0.2.0.** Where they
speak of 0.2.0, its limits or the workarounds for them, this section says what changed.

- `requirements.txt` pins `reviewproof[openai-agents]==0.3.0`. The SDK versions are unchanged.
- The workarounds of section 8 are removed: tickets come with their reviewer through
  `enqueue_for`, and the reviewers pass `reword`. Keeping each edit with the ticket's content
  stays: it is what the guide now says to do.
- `handling.yaml` sets both copies of the shipment number to `replace`. The committed planted
  errors are still the ones drafted with 0.2.0; the recipe remakes the same 18 apart from the
  time and tool version.
- Tests of how 0.2.0 behaved (ISSUES.md, I-1, I-2 and I-7) now require what 0.3.0 does.
- The week's own check of who decided each ticket stays: 0.3.0 still accepts a decision from
  anyone, and its report counts only planted items shown to someone else.

**Checked with `reviewproof` 0.3.0 installed from PyPI** into a new environment from
`requirements.txt`: all 15 checks on the simulated week passed, as did all 147 tests
and lint. Its simulated decisions, writes to the pretend system and CSV report figures (leaving
out the line that holds the log's hash) were identical to those of the same code on a
development build of 0.3.0. Reviewers are simulated, and nothing here is a result about people.

## 13. Published (Nov 29, 2026)

This use case is now in ReviewProof's public repository, in `use-cases/uc3-invoices/`. Where the
sections above speak of a separate folder with its own Git history, or of nothing being public,
they describe it before it was published. Its earlier local history is not published. It still
installs ReviewProof from PyPI, not the source in the repository. **Its planted errors are now
public: never use them with real reviewers.**
