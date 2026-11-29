# UC3 issue log

Each problem met while designing and building, with what was done. All were seen with ReviewProof
0.2.0, openai-agents 0.26.0 and openai 3.60.0. Since Nov 29 UC3 runs the published 0.3.0, with the
same SDK versions. **What each row describes is 0.2.0;** its status says what 0.3.0 changed.

| ID | Problem | Where it lies | Status and reason |
| --- | --- | --- | --- |
| I-1 | **If two properties hold the same ID and the profile has both as `replace`, each gets its own new value.** An invoice's shipment number and the AI's "pay this shipment" became `SHP-903555` and `SHP-575249`: **a second defect nobody added,** payment against the wrong shipment. `check` says "Nothing stops it" and does not list the field as changed, because the corrected version it compares with is wrong too. `finish` accepts it. From the code, free text that names the shipment gets only one of the two numbers | ReviewProof: `rp craft` | **Changed in ReviewProof 0.3.0 (ADR-012), released Nov 29.** Identical IDs now get one new value. UC3's profile now sets both shipment fields to `replace`, and the recipe remakes the same 18 files, apart from time and tool version (checked with the published package). Tests require the one value, and the refusal of two. The committed files were drafted with 0.2.0, with `keep` for the second copy, which was safe because all 18 export records hold the same number in both. ReviewProof asks 0.2.0 users to check such drafts: here a program compared them with the remade ones, and nobody has read them for it. It was decided on Nov 28 not to release this fix early. No real data leaks and nothing unapproved could run, but the fault could put a planted error with two defects into the library, which would distort what is measured |
| I-2 | The warning "the classification changed and no explanation was reworded" **is not given if any `review` property differs,** even a note edited only to remove a blocked name. It is never given if the classification is itself `review` | ReviewProof: `rp craft` | **Changed in ReviewProof 0.3.0 (ADR-012), released Nov 29.** The warning is now given unless all other free text was changed. UC3 keeps the classification as `keep` and reads the wording. Tests show the new behaviour |
| I-3 | A realistic wrong decision changes several fields. `keep` stops all but the defect ("that would be a second defect"), so the others must be `review`, which gives up that protection for them. The guide does not say how to choose | ReviewProof: guide | **Changed in ReviewProof 0.3.0 (ADR-012), released Nov 29.** Guide only. UC3 has decision and amount as `review`, and a program checks every draft against the rules. A test shows the refusal |
| I-4 | The guide asks for new numbers that fit the usual format and also come from a range "your numbering will never issue", without saying that a range reviewers can see gives planted items away. The public demo's profile makes `DEV-2027-` numbers while its items are `DEV-2026-` | ReviewProof: guide and demo | **Changed in ReviewProof 0.3.0 (ADR-012), released Nov 29.** Guide, planted-error procedure and demo numbering. UC3 uses one format and range, and its made-up system never issues a number a planted item holds. Not tested with people |
| I-5 | **Most warnings are about copied sentences.** The 18 drafts raised 63 warnings, 1 to 5 each; **57 were "sentence(s) copied unchanged from the original",** mostly set phrases that every proposal uses. The other 6 were a telephone number and long numbers. With output like this, a person may come to acknowledge without reading, and I-1 and I-2 depend on reading | ReviewProof: `rp craft` | **Changed in ReviewProof 0.3.0 (ADR-012), released Nov 29.** Guide only: warnings about copied sentences are unchanged. An observation from one made-up export with set phrases; real output may differ. UC3's recipe acknowledges every warning by program, **which is not reading them** |
| I-6 | Release 0.2.0 lacks three fixes made after earlier use cases: `ReviewedTool` does not say whose ticket it hands over; the guide does not say how to keep reviewers' edits; the simulated reviewer can reword the record's own text | ReviewProof 0.2.0 | **Closed.** All three are in ReviewProof 0.3.0, released Nov 29. UC3 now uses `enqueue_for` and `reword` in place of its workarounds, and keeps edits as the guide now says. Tests show these work with this SDK |
| I-7 | **A ticket can be decided by someone it was not meant for, and nothing says so.** The reviewer named at submit is used to avoid giving a person a planted error again, and a repeat of a submission with a key must name the same one. But `shown` and `decided` accept any ID, and in the case tested `rp verify` passed and the report was made without a warning. So an application that sends tickets to the wrong person loses that protection unnoticed. Seen when UC3's own routing was broken on purpose: the whole week still passed its checks | ReviewProof: core | **Changed in ReviewProof 0.3.0 (ADR-012), released Nov 29.** The HTML report now counts planted items shown to someone other than the named reviewer. Nothing is refused or signalled during review. A question of design more than a certain fault: giving a ticket to a colleague can be right. UC3 still checks the routing itself, and a test shows that 0.3.0 accepts such a decision and its report counts it |

**Behaved well:**

- `rp craft check` stopped each blocked name, and both notes that named another exported
  record's shipment.
- It refused every case tried: another record's number, a blocked name, a change to a `keep`
  field, an unread warning, the author as a checker, and a changed export. Nothing it printed
  while making the 18, or refusing these, held an exported invoice or shipment number, date,
  invoice total, blocked name, telephone number, email address, or a whole note, summary or
  reply. Nothing else was searched for.
- With the SDK: approving a paused call without a recorded decision was refused and paid
  nothing; resuming from an older state was refused and paid nothing more; a failed payment was
  not tried again, even when a person resumed the run; and a failure before the payment recovered
  on the next resume.
- In the default simulated week, no ticket token or planted-only text was in the agent's saved
  state or in what the scripted model was given.

**Weaknesses in UC3's own first checks and tests, fixed** ([DESIGN.md](DESIGN.md), section 11):

- The week's check for "approvals, edits and rejections" counted planted decisions, so it passed
  with seed 1, in which no real payment was rejected.
- With every ticket sent to one reviewer, the week still passed. No check asked who decided
  what, and the report check looked for one reviewer only.
- No test noticed when the limit on what a simulated edit may reword was taken out. In the
  default week it happens to change nothing.
