# Use cases

Four small applications that use ReviewProof, each from a different industry, built to find
where it is awkward or wrong. What they found led to the changes in release 0.3.0.

**Everything is made up, and the reviewers are simulated.** The use cases show that the parts
work together in these setups. They do **not** show how real reviewers behave, whether someone
else could connect ReviewProof, or that the method works.

| Folder | Use case | What it exercises |
| --- | --- | --- |
| [uc1-maintenance](uc1-maintenance/README.md) | Maintenance work orders (property management) | The core interface, with a terminal review screen |
| [uc2-refunds](uc2-refunds/README.md) | Refund decisions (online retail) | An agent that pauses for review, with LangGraph |
| [uc3-invoices](uc3-invoices/README.md) | Freight invoice approval (logistics) | Drafting planted errors with `rp craft`, and the OpenAI Agents SDK |
| [uc4-catering](uc4-catering/README.md) | Event catering orders (hotels and events) | Reviewer qualification, voiding, a change of AI version, and Pydantic AI |

Each folder has a README, a design record (`DESIGN.md`: what was approved and what changed) and
an issue log (`ISSUES.md`: what was found, mostly in ReviewProof, and what was done).

## Before you use anything here

- **These planted errors are public. Never use them with real reviewers.**
- In the first two use cases, **a person could tell some planted items from real ones.** In
  the other two, nobody has tried.
- The rules are invented to give reviewers something to check. **They are not safety, legal,
  property-management, consumer-law or food-safety advice,** nor any organisation's procedure.
  People, places, companies and numbers are made up.
- **Nobody independent has checked them.** One person doing every step gives no independent
  approval. The two checks `rp craft` asks for were not done in the third use case, and most
  of the fourth's planted errors were made by program.
- **No outside quality specialist has reviewed them.** They are not validation evidence.
- No AI model is used, and no API key is needed.

## Run one

Each use case installs ReviewProof **from PyPI**, at the version its requirements pin, **not**
the source in this repository. Give each its own virtual environment, in its own folder. For
the first:

```bash
cd use-cases/uc1-maintenance
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m uc1.simulate runs/week-1
pytest
```

Its README says how to run the others. The fourth needs Python 3.11 or later, and on Windows a
short folder path.

On each push, GitHub Actions runs each use case's simulated run and tests on Linux with
Python 3.12. Because each pins a release, a change to the source here does not change what
they run until their pins move. They are not part of the PyPI package.
