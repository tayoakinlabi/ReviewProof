# UC4 issue log

Q-1 to Q-5 were found with `reviewproof==0.2.0` and `pydantic-ai-slim==2.76.0` from PyPI, and
Q-6 on a development build of 0.3.0, all on made-up data with simulated reviewers. **Since Nov 29
UC4 runs the published 0.3.0,** with the same Pydantic AI version. What Q-1 to Q-5 describe is
0.2.0; each status says what 0.3.0 changed. Figures "on 0.3.0" are from the default weeks run
with the published package.

| ID | What happens | Where | Status |
| --- | --- | --- | --- |
| Q-1 | **ReviewProof lets the settings of whoever opens it, or asks, decide which AI version counts. It can cancel every pass, and it can also report someone as qualified who should not be (corrected Nov 28, below).** (a) Opening it once with settings that name another version cancels every qualification pass for the current one. Nothing else need be done. `rp qualify status`, which reads like a check, does it too. Going back does not restore the passes, and the log keeps the change for good. The only notice is a logged warning. From the code, `rp plant void` and its steps open ReviewProof the same way. So one outdated script could stop all qualified review. (b) A process opened before the change and still running submits old-version items **without recording a change,** and a pass under the new version still counts. (c) A session sat through such a process after the change **makes that process report the reviewer as qualified,** while a process with current settings does not. **Correction:** this log and the approved draft first said that Q-1 fails safe. That was wrong: UC4 had only opened new processes. (b) and (c) were found while drafting the package changes, on 0.2.0 and on the source, and two UC4 tests now show them. The weeks were not affected: each step is a new process with one settings file | ReviewProof: core and `rp qualify` | **Fixed in ReviewProof 0.3.0 (ADR-013), released Nov 29.** Only a new submission or a registration records a change, and qualification goes by the version on record, whoever asks. UC4's tests now require this, for opening, `rp qualify status` and both cases of a process left open. Guides warn 0.2.0 users. UC4 keeps one settings file read in one place, and a week check finds any extra record |
| Q-2 | **Nothing shows afterwards that someone not qualified decided live work.** ReviewProof says it does not stop them. Its report says nothing about qualification, so a broken check in the application would pass unseen. With the application's check broken on purpose, unqualified IDs decided tickets, the log verified, and neither report said anyone was not qualified | ReviewProof: report | **Changed in ReviewProof 0.3.0 (ADR-013), released Nov 29.** The report counts live decisions without a pass that counted then. Nothing is blocked. On 0.3.0 it counted 0 of 244, as UC4's own check did, and a test with the application's check broken shows it counting them. UC4 checks before giving a ticket and before recording a decision, and `uc4/audit.py` works out from the log, without `status()`, whether anyone slipped through. It reads which planted error each void took from `planted.db` |
| Q-3 | After a version change, **a call paused under the old version can still be decided and carried out,** even by someone with no pass. `status()` only answers for the version in the settings, and asking about the old one means opening old settings, which causes Q-1 | ReviewProof: core | **Changed in ReviewProof 0.3.0 (ADR-013), released Nov 29.** Guidance, and the report counts decisions on items of another version: on 0.3.0, 24 of 244, the tickets that waited through the change. Such calls can still be decided and run, and a test shows it. UC4 holds such tickets until someone qualified under the new version decides them |
| Q-4 | If the application's `reviewer` function gives a new name after a ticket is handed on, the resumed run stops. The documentation says the answer must not change. The error does not say whether the target, content or reviewer differs. Nothing is written, and with the first name restored the same stored pause resumed | ReviewProof: error message | **Changed in ReviewProof 0.3.0 (ADR-013), released Nov 29.** The refusal now says which of target, content and reviewer differ. UC4 keeps the name given at submission apart from who holds the ticket |
| Q-5 | **Handing a waiting ticket on can show a planted error the new holder has already met.** ReviewProof chooses a planted error the **named** reviewer has not met. The application cannot choose a safe new holder, because it does not know which ticket is planted. In the default weeks, 8 planted decisions were by someone other than the named reviewer, and all 3 second sights were among them. They are left out of scores and counted as repeats. 0.2.0 does not say that routing caused them | ReviewProof: core | **Changed in ReviewProof 0.3.0 (ADR-013), released Nov 29.** Guidance only: ReviewProof cannot suggest a safe person without showing which ticket is planted. A UC4 test shows that every second sight came from a hand-over. On 0.3.0 the report counted 8 of 44 planted items shown to someone other than the one named, and 3 repeat sightings |
| Q-6 | **Found checking a 0.3.0 development build, Nov 29.** ReviewProof's integration guide now says to move together the tickets that arrived together when passing them on. Through `ReviewedTool`, neither `enqueue` nor the new `enqueue_for(ticket, reviewer)` says which action a ticket belongs to, so the application cannot tell which arrived together. With `submit()` itself it can, from the list returned | ReviewProof: `ReviewedTool` or its guide | **Fixed in ReviewProof 0.3.0's guide (ADR-014),** released Nov 29. No ReviewProof code changed: nothing found needs the pairs to move together. The guide says to pass tickets on by a rule that treats every ticket alike, and to ignore a ticket already held, or a repeated submission takes it back. UC4 has dropped the workaround: it uses `enqueue_for`, keeps no key with a ticket and hands each waiting ticket on by itself. A check and a test that expected one person to keep a pair were changed. In the default weeks 4 of 44 pairs were decided by two people. Kept edits are still filed under the key `settle()` returns after a decision, as the guide's code does |

**Seen again, already logged by earlier use cases:** 0.2.0 lets a simulated edit reword any
text, and does not tell `enqueue` whose ticket it is. 0.3.0 changed both, and UC4 uses `reword`
and `enqueue_for`. With 18 live planted errors and three reviewers, a planted error was due and
none could be used 9 times in the default weeks on 0.2.0. 0.2.0's report did not say how that
can happen while some are ready; 0.3.0's does.

**An observation, with no change proposed:** the Pydantic AI guide says not to resume a run
after `RunStopped`. When the failure came before the write was asked for (an edit that could not
be read, or a changed reviewer name), resuming the stored pause worked and wrote once. After a
failed write it was refused. The guide's advice is the cautious one. A test shows both.

**Behaved well:** a fail, a retake with new items, and refusal of a retake with items already
met; voiding ended exactly the pass that needed the voided item, and left one that had missed
it; a version change lapsed every pass; no session wrote anything or used a live planted error;
paused runs resumed from disk in new programs, waited while undecided and refused a second
write; a ticket decided by its new holder was carried out when the first name was kept.

**Weaknesses in UC4's own first checks and tests, fixed** ([DESIGN.md](DESIGN.md), section 11):

- The check of who decided each ticket compared the application's records with each other. It
  now uses the reviewer in ReviewProof's log.
- The check of session results read only the application's copy. It now reads the log too.
- A test that real orders never take a planted number would have passed without the rule that
  ensures it.
