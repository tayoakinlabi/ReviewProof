# ADR-012: Changes from the third use case

- **Status:** Accepted
- **Date:** 2026-11-28

## Context

A third use case drafted 18 planted errors with `rp craft` from a made-up export, and ran an
agent with release 0.2.0 and the OpenAI Agents SDK 0.26.0, with simulated reviewers. **It was
not used with real data, real reviewers or a real queue.** Checking its findings against
today's code, on invented records, showed more variants of the first.

1. **`rp craft` can add a defect that nobody added.** It gives each property handled as
   `replace` its own new value, without comparing the originals. In every case below, nothing
   stopped the draft, no warning was about the identifiers, and the list of what differs from
   the original did not name them.

   | The originals | What came out |
   | --- | --- |
   | Two properties hold one ID, such as an invoice's shipment and the shipment to be paid | Each gets a different new value, so the item pays the wrong shipment. Text that names it gets only one of the two |
   | Two **different** IDs are given the same new value | Text that told them apart now reads "Book SHP-200001, not SHP-200001" |
   | One ID is inside another, such as an order and its line | The new values are unrelated, so the line no longer belongs to the order |
   | One ID is written two ways, such as with and without a hyphen | Each gets a different new value, and the text gets only one |

   A planted error with two defects distorts what is measured: a reviewer who finds the one
   nobody meant, and edits that property, is scored as missing the other.
2. **The warning for an unchanged explanation is easily lost.** It is given only if **every**
   `review` property is unchanged. Editing any one of them, even only to remove a blocked name,
   silences it. If the classification is itself `review`, it is never given.
3. **Wrong decisions that change several properties.** `keep` refuses any change besides the
   defect, so properties that follow from the defect must be `review`, which gives up that
   protection for them. The guide does not say how to choose.
4. **New identifiers can give planted errors away.** The guide asks for new values from a range
   "your numbering will never issue". If reviewers can see that range, they can pick the
   planted errors out. The public demo does this: its handling profile makes `DEV-2027-`
   numbers while its items are `DEV-2026-`, and in a demo run the real proposals are
   `DEV-2025-` and 80 of its planted errors are numbered from `DEV-2026-9001`.
5. **Most warnings were about copied sentences.** The 18 drafts raised 63 warnings, 1 to 5 each.
   57 were for sentences copied unchanged, mostly set phrases that every proposal used. 6 of
   those 57 were in the correct value, which the tool takes from the original itself. The other
   6 were a telephone number and long numbers. The use case's script acknowledged every warning
   without reading it.
6. **A ticket can be decided by someone it was not meant for, and nothing says so.** The
   reviewer named at submission is used to choose a planted error that person has not met, and a
   repeat of a submission with a key must name the same one. But `shown()` and `decided()`
   accept any reviewer. With every ticket sent to one of two reviewers, the use case's simulated
   week still passed all the checks it then had, including verification. If the person who sees
   a planted error has met it before, they may remember it. That second sight is already left
   out of scores and counted as a repeat, but nothing says that routing was the cause.

A seventh finding, that release 0.2.0 lacks three fixes, needs no new decision: they are in
the source under [ADR-010](0010-changes-from-the-first-use-case.md) and
[ADR-011](0011-changes-from-the-second-use-case.md), and await release.

## Decision

Make `rp craft` keep identifiers consistent, give its explanation warning more reliably,
improve the guidance, and add one figure to the report. No database change, and no change to
what the gate, guard or log do. **Release with 0.3.0.** On 28 November 2026 the maintainer
decided that the first fix is not released earlier.

### 1. One identifier, one new value

These apply to the `replace` properties of the item being drafted. "Matches" means what the
tool's search treats as the same value: it ignores, among other things, capital letters,
spaces, hyphens and underscores.

- **Identical originals get one new value.** Give it with `--set` for any one of them, or let a
  pattern make it once. Different `--set` values for them are refused. If their patterns differ
  and none is set, the tool asks for `--set`. The value must fit every one of those properties,
  as text or a number as each requires.
- **Originals that match but are written differently** need a `--set` value for each, and the
  values must match too. The tool cannot know how to write one in the other's way. Text that
  mentions the identifier gets one of those spellings.
- **Originals that do not match must get new values that do not match.** A value you give that
  breaks this is refused. A pattern tries again.
- **One original inside another** gives a **warning** when the new values are not related the
  same way: "the original of `a` is inside the original of `b`, but their new values are not.
  If one depends on the other, set both." It is a warning, not a refusal, because a short value
  can be inside a longer one by chance. It must be acknowledged, and its code covers both new
  values.

`start`, `defect`, `check` and `finish` all apply the two refusals, so a working file made by
0.2.0 that breaks them is refused: start it again. No message repeats a value from the export.

**Planted errors already drafted are not found.** ReviewProof keeps nothing that identifies an
original, so it cannot compare them. The changelog and release notes will say: check every
planted error that `rp plant list` marks `[from real output]`, if its handling profile
replaces two or more properties. Values that should agree, or differ, must still do so, in the
text too. Retire a faulty one and draft it again under a new ID. If it was used,
[void it](0008-voiding-planted-errors.md) as `more_than_one_defect`.

**Until 0.3.0:** with 0.2.0, give every `replace` property its value with `--set`, even one
that has a pattern, and make the new values relate as the originals do. The writing guide on
the main branch carries this warning, with the check above, which the maintainer approved with
this record. The documentation that release 0.2.0 links to does not show it.

*Corrected during implementation:* this record first advised setting one of two properties
that always hold the same ID to `keep`. That covered one of the four cases, did not work for
numbers, and would have copied a real ID unchanged if the two ever differed. `--set` for
every property was then tried with the 0.2.0 package on invented records: all four cases came
out right, numbers included. 0.2.0 still checks none of it.

### 2. When the explanation warning is given

For `wrong_classification`, **warn unless there is at least one `review` property besides the
defect field and every such property has changed.** The message names those that have not:
"the classification changed, and these read as before: `summary`, `reply_to_carrier`. Check
that none argues for the old one."

Wherever 0.2.0 warns, this warns too. It will also warn when what is unchanged explains
nothing, such as an incoming request handled as `review`: the tool cannot tell which
properties are explanations.

### 3. Guide: defects that carry other properties with them

The [writing guide](../guides/writing-planted-errors.md#the-handling-profile) gains:

> **A realistic wrong decision can change several properties,** such as a decision and the
> amount that follows from it. The planted error still has one defect field. `keep` refuses any
> other change, so a property that may need to follow a defect must be `review`. **That gives
> up the protection for it in every draft on the queue.** `rp craft check` prints "Differs from
> the original in:". For each name there besides the defect field, you must be able to say how
> it follows from the defect, or why the text needed rewording. Anything else is a second
> defect. If a reviewer could put the item right only by editing several properties, expect
> `reject`.

### 4. New identifiers and dates

The guide's two places on new identifiers say instead:

> **A new identifier must match no real record, now or later, and nothing a reviewer can see
> may set it apart.** A prefix, year or block of numbers used only for planted errors does the
> first and fails the second: whoever learns it can pick out every one. Where you can, use your
> normal format and range, and have your numbering system skip those particular numbers.
> **Whoever can see the list of them can tell which items are planted,** so protect it like
> `planted.db`. If your system cannot skip numbers, decide with whoever runs it what else
> prevents a match, and record what a reviewer could notice. ReviewProof cannot check either
> thing.

It also gains, under dates: "If the day of the week matters in your work, move dates by a
multiple of 7."

- Both approval checklists (the guide and the planted-error procedure) say: "Its identifiers
  cannot match a real record, **and nothing about them sets it apart**."
- The procedure's row "The reserved ranges that new identifiers come from" becomes "How new
  identifiers are kept from matching a real record without setting planted errors apart, and
  who can see which they are".
- **Demo:** the handling profile's pattern becomes `DEV-2026-{4 digits}`. In a demo run, real
  proposals and the planted errors it makes get numbers in one format from one mixed range,
  none shared. The simulated reviewers do not use the numbers.

This changes the advice in [ADR-009](0009-planted-errors-from-real-output.md) to take new
values from a reserved range.

### 5. Copied sentences: the guide only

What is warned about does not change. The guide gains:

> If your AI system uses set phrases, most warnings will be about copied sentences. That
> includes the correct value, which the tool takes from the original. **Read each one. Do not
> acknowledge warnings by script:** a warning may be the only thing that makes you look at text
> holding real information.

### 6. Report planted items that reached someone else

The HTML report's "Health of the planted-error programme" gains **"Planted items shown to
someone other than the reviewer named for them"**, for each queue and the report's period:

- It counts each planted item once if anyone other than the named reviewer was shown it,
  whether or not it has been decided.
- If no planted item in scope had a named reviewer, it says **"not checked: no reviewer was
  named"**, never 0. If only some had one, it says how many were checked.
- When it is above 0, a note says: passing work to a colleague can be right, but the planted
  error was chosen as one the **named** person had not met. If you did not pass work on, check
  how tickets are routed.
- The report also says what the figure cannot show. It covers planted items only, where seeing
  one again matters. It comes from the restricted database, whose rows the software refuses to
  change but **the log's commitment does not cover the reviewer's name.**

It names nobody. The integration guide's rule on routing adds that ReviewProof does not enforce
it, and the planted-error procedure's table of warning signs gains this figure. A new
requirement, **REQ-066:** in the report, say how many planted items were shown to someone other
than the reviewer named when they were submitted, and how many could be checked. The risk
assessment lists it under the risk that reviewers can tell which items are planted.

## Alternatives not chosen

**For identifiers:**

- **Only copy one new value to identical originals.** It fixes what the use case met and leaves
  the other three cases.
- **Warn instead of refusing** when identical originals would differ, or different ones match.
  There is no good reason for either, and a warning can be acknowledged without being read.
- **Refuse when one original is inside another.** Authors would have to invent relations
  between values that have none.
- **Let the profile declare which properties are linked.** More to keep correct, and the
  originals already show when two are identical.

**For the other drafting findings:**

- **Let the profile list which properties are explanations.** The warning could be narrower,
  but a property left off the list would silence it without a sign.
- **Let a draft declare which other properties follow from the defect,** and refuse the rest.
  It would keep the protection, but the author who adds a second defect by mistake can also
  declare it.
- **Warn for each changed property besides the defect.** It would add to warnings that are
  already many.
- **Silence copied-sentence warnings for approved set phrases,** or for sentences found in many
  exported items. A name or detail that recurs would be silenced too, and what enters
  `planted.db` cannot be taken out. The evidence is one made-up export. Reconsider with
  experience of real output.

**For routing:**

- **Refuse `shown()` or `decided()` from anyone but the named reviewer.** It would block handing
  work over. After a plain `submit()` without a key, no name is kept for real items, so only
  planted ones could be refused, **which would show which items are planted.** Refusing real
  and planted alike would mean keeping that name too, which needs a database change.
- **Tell the application when it happens,** by an error, a log message or an alert. The same
  problem: a signal that only planted items cause reaches code beside the review screen.
- **Document it only.** Cheaper, but a routing fault would stay invisible.
- **Add the name to the log's commitment.** It changes the evidence format, which a health
  figure does not justify.

## Consequences

- **No database change.** `oversight.db` and `planted.db` stay at schema version 4, and
  existing logs verify as before.
- **Some `rp craft` commands that 0.2.0 accepted are refused:** different values for one
  identifier, and one value for two. Drafts of the classification kind can have a new warning,
  and so can drafts with one identifier inside another. A script that acknowledges a fixed list
  of codes will stop.
- Finished planted-error files are not changed, and import as before.
- **Consistency is only checked between `replace` properties.** The tool still cannot tell that
  two values depend on each other if neither is inside the other, such as a number and its check
  digit, or a lot number and its product's series. Nor does it compare a new value with an
  identifier that appears only in free text.
- The routing figure shows that a named reviewer was not the one who saw an item, not why.
- REQ-059's wording gains: "giving one identifier one new value, and different identifiers
  different ones". REQ-061 and REQ-059 are added to the risk that planted errors are not really
  defective.
- Release 0.3.0's notes must say how to check planted errors already drafted, and that **no
  outside quality specialist has reviewed these changes and they have not been tested with
  independent reviewers or on a real queue.**

## Checks before accepting an implementation

- Each row of the table in the context is a test. Identical originals, text and numbers, get one
  value from `--set` or one pattern run, and the text agrees. Each refusal is tested at `start`
  and on a hand-edited or 0.2.0 working file. The inside-another warning is given, and is not
  given when the new values keep the relation. No new message repeats an exported value.
- The explanation warning is tested wherever 0.2.0 gave it, where one of several properties was
  edited, where the classification is `review`, and where all other `review` properties changed.
- The demo's new numbers share one format and range, none repeats, and its simulated decisions
  and figures are as before.
- The routing figure is tested for: nobody else, someone else before and after a decision,
  one item shown to two others, no named reviewer, only some named, a voided planted error, and
  the report's period. Nothing at submission or review behaves differently.
- REQ-059 and REQ-066 have tagged tests, and the validation pack's checks and traceability
  matrix pass.
- Databases made by 0.2.0 open without an upgrade, and their logs verify.
- Breaking each new safeguard makes a test fail.
- A copy of the third use case, with a package built from the new code, sets both copies of its
  duplicated ID to `replace`, remakes its planted errors, and passes its checks and tests.

## How the implementation was checked

**Details settled while building it:**

- A replaced value with nothing the search can find, such as an empty one or a lone hyphen,
  identifies nothing, so the rules for identifiers leave it alone.
- The report always says how many planted items could be checked, as REQ-066 asks, not only
  when some could not. Voided planted errors are counted: the figure is not a score. The CSV
  table does not carry it.
- Where the item has no other free text, the classification warning says so, because it has no
  property to name.

**Checks:**

- Automated tests cover the cases in the list above. The demo gave the same simulated decisions
  and the same figures in its CSV table with the new numbers as with the old, with each of
  three seeds, leaving out the row that holds the log's head. These were compared by hand.
- On 28 November 2026, databases made by release 0.2.0 from PyPI were verified by the new code
  against a head that 0.2.0 had exported, then reported on and added to without an upgrade, and
  verified against that head again.
- The same day, a copy of the third use case, with a package built from the new code, set both
  copies of the shipment number to `replace` and remade its 18 planted errors. Apart from the
  time of drafting, they were identical to those 0.2.0 had made. Its four tests that recorded
  0.2.0's behaviour in findings 1 and 2 were rewritten, as five, to require the new behaviour:
  unchanged, two of them failed, and two passed only because the warning is now worded
  differently. All its tests and the checks of its simulated week then passed.
- Breaking each of 34 safeguards in turn, four of them in the demo, made a test fail.
- The advice for 0.2.0 was tried with that release on invented records, one for identical text,
  identical numbers, different identifiers, one inside another and one written two ways.
- **Not checked:** whether authors follow the guide, including the advice for 0.2.0, or read
  warnings; whether the advice on identifiers stops reviewers telling planted items apart,
  which nobody has tried with people; the routing figure on any real routing; and any export of
  real data.

