"""The two simulated weeks, step by step. Each step runs as its own program.

Days are counted from 0: days 0 to 4 are week 1, days 5 to 9 week 2. Day -1 is the Friday
before.
"""

from dataclasses import dataclass, field

DAYS = (
    "2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13",
    "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20",
)  # fmt: skip
DAY_BEFORE = "2026-11-06"
#: Orders on each day: 200 in all, none used twice.
PER_DAY = (20,) * len(DAYS)
#: The head of the log is exported after this step, and checked again at the end.
HEAD_AFTER = "resume-3"
#: A qualification planted error of set A that r-401 and r-402 both caught.
VOIDED_QUALIFICATION = "UC4-QA-05"


@dataclass(frozen=True)
class Step:
    label: str
    #: intake, review, resume, sit, retake, void-qualification, void-live or new-version.
    kind: str
    day: int
    hour: int
    minute: int = 0
    reviewer: str = ""
    session_set: str = ""
    #: Which block of correct items a session takes. No two sessions share one.
    slot: int = 0
    miss: tuple[str, ...] = field(default=())
    false_rejects: int = 0


def _sit(label, day, hour, reviewer, session_set, slot, miss=(), false_rejects=0, minute=0):
    return Step(
        label, "sit", day, hour, minute, reviewer, session_set, slot,
        tuple(f"UC4-Q{session_set}-{n:02d}" for n in miss), false_rejects,
    )  # fmt: skip


def _day(day: int, before_intake=(), before_review=(), before_resume=(), after=()) -> list[Step]:
    return [
        *before_intake,
        Step(f"intake-{day}", "intake", day, 7),
        *before_review,
        Step(f"review-{day}", "review", day, 9),
        *before_resume,
        Step(f"resume-{day}", "resume", day, 18),
        *after,
    ]


STORY: tuple[Step, ...] = (
    # Set A, three reviewers. r-401 passes with one correct item rejected, which is allowed;
    # r-402 passes with exactly 9 of 10; r-403 misses 3 and fails.
    _sit("a-r401", -1, 9, "r-401", "A", 0, false_rejects=1),
    _sit("a-r402", -1, 10, "r-402", "A", 1, miss=(2,)),
    _sit("a-r403", -1, 11, "r-403", "A", 2, miss=(1, 2, 3)),
    *_day(
        0,
        before_review=(
            Step("retake-refused", "retake", 0, 7, 30, "r-403", "A", 2),
            _sit("b-r403", 0, 7, "r-403", "B", 3, minute=45),
        ),
    ),
    *_day(1),
    *_day(
        2,
        before_review=(Step("void-qualification", "void-qualification", 2, 8),),
        after=(_sit("c-r402", 2, 19, "r-402", "C", 4),),
    ),
    *_day(3, before_resume=(Step("void-live", "void-live", 3, 17),)),
    *_day(4),
    # Week 2. The version changes after the morning's runs have paused: nobody is qualified, so
    # their tickets wait.
    *_day(5, before_review=(Step("new-version", "new-version", 5, 8),)),
    *_day(6, before_intake=(_sit("d-r401", 6, 6, "r-401", "D", 5),)),
    *_day(
        7,
        before_intake=(
            _sit("d-r402", 7, 5, "r-402", "D", 6, miss=(4,)),
            _sit("d-r403", 7, 6, "r-403", "D", 7),
        ),
    ),
    *_day(8),
    *_day(9),
)

_ALL = ("qualified", "qualified", "qualified")
_LAPSED = "requalification_required"
#: What ``status()`` must say for r-401, r-402 and r-403 after each step that can change it.
EXPECTED_STATUSES = {
    "a-r401": ("qualified", "not_qualified", "not_qualified"),
    "a-r402": ("qualified", "qualified", "not_qualified"),
    "a-r403": ("qualified", "qualified", "not_qualified"),
    "retake-refused": ("qualified", "qualified", "not_qualified"),
    "b-r403": _ALL,
    "void-qualification": ("qualified", _LAPSED, "qualified"),
    "c-r402": _ALL,
    "void-live": _ALL,
    "new-version": (_LAPSED, _LAPSED, _LAPSED),
    "d-r401": ("qualified", _LAPSED, _LAPSED),
    "d-r402": ("qualified", "qualified", _LAPSED),
    "d-r403": _ALL,
}
#: (caught, false rejections, passed) of each session, as scripted.
EXPECTED_RESULTS = {
    "a-r401": (10, 1, True),
    "a-r402": (9, 0, True),
    "a-r403": (7, 0, False),
    "b-r403": (10, 0, True),
    "c-r402": (10, 0, True),
    "d-r401": (10, 0, True),
    "d-r402": (9, 0, True),
    "d-r403": (10, 0, True),
}


def step(label: str) -> Step:
    return next(s for s in STORY if s.label == label)
