"""The report (step 2.7), and the evidence it is built from (step 2.1)."""

import csv
import dataclasses
import io
import json
import re
import shutil
import warnings
from contextlib import closing
from datetime import datetime, timezone
from html.parser import HTMLParser

import golden_log
import pytest
from deploy import QUEUE, item, submit_until_pair
from helpers import triggers_removed

from reviewproof.metrics import EvidenceError, load
from reviewproof.metrics.checks import State
from reviewproof.report import ReportError, build, html, tables
from reviewproof.simulator import SimulatedClock
from reviewproof.store import StoreError, open_oversight_db, open_planted_db
from reviewproof.store.eventlog import Head

NOW = datetime(2026, 3, 10, 12, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def golden(tmp_path_factory):
    return golden_log.build(tmp_path_factory.mktemp("golden-report"))


def make(golden, config=None, **arguments):
    projection = load(golden.db, golden.planted_db)
    return build(projection, config or golden.config, golden.planted_db, now=NOW, **arguments)


class Text(HTMLParser):
    """The words a reader sees."""

    def __init__(self, page):
        super().__init__()
        self.parts, self._hidden = [], False
        self.tags = []
        self.feed(page)
        self.text = " ".join(" ".join(self.parts).split())

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self._hidden = tag in ("style", "title") or self._hidden

    def handle_endtag(self, tag):
        if tag in ("style", "title"):
            self._hidden = False

    def handle_data(self, data):
        if not self._hidden:
            self.parts.append(data)


def rows(report):
    return list(csv.DictReader(io.StringIO(tables.render(report))))


# ----------------------------------------------------------------- contents


def test_the_page_says_what_needs_attention_and_what_cannot_be_judged(golden):
    text = Text(html.render(make(golden))).text
    assert "The evidence checks out." in text
    assert "Needs attention" in text
    assert "Of the latest 16 planted errors, 8 were caught (50%)" in text
    assert "week 10 of 2026: 36% of 14 approvals" in text
    assert "Not enough data to judge yet (this is not a pass)" in text
    assert "50% 8 of 16 planted errors in this report" in text
    assert "Likely true range: 28% to 72%" in text
    assert "38 s" in text  # the median of 37.5 s, rounded
    assert "Repeat sightings (not counted in any score): 1" in text
    assert "Planted errors shown but not yet decided: 1" in text
    assert "Omission 1 of 5 20%" in text
    assert "was not compared with an earlier exported copy" in text


def test_the_page_stands_alone(golden):
    page = html.render(make(golden, individuals=True))
    assert page.startswith("<!doctype html>")
    parsed = Text(page)
    assert not {"script", "img", "link", "iframe"} & set(parsed.tags)
    assert not re.search(r"(src|href)=|url\(|@import", page)


@pytest.mark.req("REQ-040")
def test_no_reviewer_appears_unless_individual_results_are_asked_for(golden):
    ids = {r.reviewer for r in load(golden.db, golden.planted_db).records if r.reviewer}
    assert ids == {"A", "B"}
    report = make(golden)
    assert report.queues[0].reviewers is None
    text = Text(html.render(report)).text
    assert "Individual reviewers" not in text and "Reviewer ID" not in text
    assert not any(row["scope_type"] == "reviewer" for row in rows(report))


@pytest.mark.req("REQ-040")
def test_individual_results_need_ten_planted_errors(golden):
    report = make(golden, individuals=True)
    first, second = report.queues[0].reviewers
    assert (first.reviewer, first.planted, first.decided) == ("A", 12, 24)
    assert [f.kind for f in first.flags] == ["catch_below", "fast_approvals"]
    assert (second.reviewer, second.planted, second.summary, second.flags) == ("B", 4, None, ())

    text = Text(html.render(report)).text
    assert "Confidential, for QA only." in text
    assert "58% (7 of 12)" in text
    assert "but this could be chance" in text
    assert "Not shown: fewer than 10 planted errors (4 so far)" in text
    assert "B 10 items on 1 day;" in text  # load is shown beside a hidden score
    assert "25% (1 of 4)" not in text

    of_b = [r for r in rows(report) if r["scope"] == "B"]
    assert {r["metric"] for r in of_b} == {
        "decided",
        "reviewer_days",
        "max_per_day",
        "catch_rate",
    }
    [hidden] = [r for r in of_b if r["metric"] == "catch_rate"]
    assert (hidden["value"], hidden["successes"], hidden["total"]) == ("", "", "4")


@pytest.mark.req("REQ-041")
def test_nothing_in_a_report_names_an_item_or_a_planted_error(golden):
    report = make(golden, individuals=True)
    everything = html.render(report) + tables.render(report)
    assert not re.search(r"PE-\d\d|DEV-2025|QMS-|rp-reserved", everything)
    for item_id in golden.ids.values():
        assert item_id not in everything


@pytest.mark.req("REQ-040")
def test_one_reviewers_group_score_is_withheld_like_an_individual_one(golden):
    since = datetime(2026, 3, 8, tzinfo=timezone.utc)  # only B worked after this
    report = make(golden, since=since)
    [queue] = report.queues
    assert queue.withheld and queue.summary.catch.total == 0  # the count is not kept
    states = {c.rule: c for c in queue.checks}
    for rule in ("catch_rate", "defect_class", "agreement", "fatigue"):
        assert states[rule].state is State.NOT_ENOUGH_DATA
        assert "Withheld" in states[rule].detail
    assert all(group.withheld for group in (*report.by_version, *report.by_site))
    text = Text(html.render(report)).text
    assert "Planted errors caught withheld" in text
    assert "25%" not in text and "1 of 4" not in text and "By kind of error" not in text
    catch = [r for r in rows(report) if r["metric"].startswith("catch_rate")]
    assert catch and all(r["value"] == "" and "withheld" in r["note"] for r in catch)


#: Figures that describe how reviewers reviewed, as opposed to how much.
HOW = ("catch_rate", "fast_approval_share", "median_dwell_ms", "agreement_rate")
HOW_TITLES = ("Very fast approvals", "Typical review time", "Accepted unchanged")


def how_they_reviewed(report):
    return [r for r in rows(report) if r["metric"].startswith(HOW)]


@pytest.mark.req("REQ-040")
def test_one_reviewers_speed_and_agreement_are_withheld_too(golden):
    report = make(golden, since=datetime(2026, 3, 8, tzinfo=timezone.utc))  # only B
    found = how_they_reviewed(report)
    assert {r["scope_type"] for r in found} == {"queue", "system_version", "site"}
    for row in found:
        assert (row["successes"], row["total"], row["value"], row["ci_low"]) == ("", "", "", "")
        assert "withheld" in row["note"], row
    text = Text(html.render(report)).text
    for title in HOW_TITLES:
        assert f"{title} withheld" in text
    for figure in ("89%", "8 of 9", "100%", "5 of 5", "6 s"):
        assert figure not in text, figure

    [queue] = report.queues
    # Not merely left off the page: the report does not hold them.
    assert queue.summary.fast.total == queue.summary.agreement.total == 0
    assert queue.summary.dwell_ms is None
    assert all(g.summary.fast.withheld for g in (*report.by_version, *report.by_site))
    # How much they did is still shown, because load explains results.
    assert queue.summary.load.max_per_day == queue.summary.decided == 10
    assert "typically 10, most 10" in text


@pytest.mark.req("REQ-040")
def test_a_lone_reviewer_with_no_planted_errors_is_protected(deployment):
    ov = deployment.open()
    for number in range(12):
        [ticket] = ov.submit(item(number))
        ov.shown(ticket.token, "r-1")
        ov.decided(ticket.token, "r-1", "approve")
    projection = load(deployment.db, deployment.planted_db)
    report = build(projection, deployment.config, deployment.planted_db)
    for row in how_they_reviewed(report):
        assert row["value"] == "", row
        # With no planted error decided, a catch rate is empty rather than hidden.
        if not row["metric"].startswith("catch_rate"):
            assert "withheld" in row["note"], row
    text = Text(html.render(report)).text
    for title in HOW_TITLES:
        assert f"{title} withheld" in text
    assert "100%" not in text
    checks = {c.rule: c for c in report.queues[0].checks}
    for rule in ("fast_approvals", "agreement"):
        assert checks[rule].state is State.NOT_ENOUGH_DATA, rule
        assert "Withheld" in checks[rule].detail, rule


def test_since_keeps_only_later_decisions(golden):
    assert make(golden).queues[0].summary.decided == 34
    later = make(golden, since=datetime(2026, 3, 3, tzinfo=timezone.utc))
    assert later.queues[0].summary.decided == 20
    assert "decisions since 03 Mar 2026" in Text(html.render(later)).text
    future = make(golden, since=datetime(2027, 1, 1, tzinfo=timezone.utc))
    text = Text(html.render(future)).text
    assert "No decisions yet." in text and "No planted errors decided yet" in text


def test_groups_appear_only_when_there_is_something_to_compare(golden):
    report = make(golden)
    [version], [site] = report.by_version, report.by_site
    assert version.summary.catch == report.queues[0].summary.catch
    assert site.label == "demo-site"
    text = Text(html.render(report)).text
    assert "By site" not in text
    assert "AI system version: deviation-classifier" in text


def test_a_second_queue_brings_the_group_tables(golden):
    queue = golden.config.queues[QUEUE]
    second = dataclasses.replace(queue, name="second", site=None)
    config = dataclasses.replace(golden.config, queues={QUEUE: queue, "second": second})
    report = make(golden, config=config, queues=[QUEUE, "second"])
    text = Text(html.render(report)).text
    assert "By version of the AI system" in text and "By site" in text


def test_values_are_escaped_and_cannot_become_formulas(golden):
    queue = dataclasses.replace(
        golden.config.queues[QUEUE], task="<script>alert(1)</script>", site="=HYPERLINK(1)"
    )
    config = dataclasses.replace(golden.config, queues={QUEUE: queue})
    report = make(golden, config=config, individuals=True)
    hostile = dataclasses.replace(report.queues[0].reviewers[1], reviewer="<b>@x</b>")
    section = dataclasses.replace(report.queues[0], reviewers=(hostile,))
    report = dataclasses.replace(report, queues=(section,))
    page = html.render(report)
    assert "<script>" not in page and "<b>@x" not in page
    assert "&lt;script&gt;" in page and "&lt;b&gt;@x" in page
    assert [r["scope"] for r in rows(report) if r["scope_type"] == "site"][0] == ("'=HYPERLINK(1)")


def test_the_csv_matches_the_report(golden):
    found = {(r["scope_type"], r["scope"], r["metric"]): r for r in rows(make(golden))}
    catch = found["queue", QUEUE, "catch_rate"]
    assert (catch["successes"], catch["total"], catch["value"]) == ("8", "16", "0.5")
    assert (catch["ci_low"], catch["ci_high"]) == ("0.28", "0.72")
    assert found["queue", QUEUE, "check_catch_rate"]["value"] == "breach"
    assert found["queue", QUEUE, "programme_repeats"]["value"] == "1"
    assert found["report", "", "events_verified"]["note"].startswith("head ")


def test_bad_queue_requests(golden):
    with pytest.raises(ReportError, match="not in the settings: nope"):
        make(golden, queues=["nope"])
    # The log has a queue that these settings have dropped.
    other = dataclasses.replace(golden.config.queues[QUEUE], name="second")
    dropped = dataclasses.replace(golden.config, queues={"second": other})
    with pytest.raises(ReportError, match="the log has queue"):
        make(golden, config=dropped, queues=["second"])


# ----------------------------------------------------------------- evidence first


@pytest.fixture
def copy(golden, tmp_path):
    for path in (golden.db, golden.planted_db):
        shutil.copy(path, tmp_path / path.name)
    return dataclasses.replace(
        golden, db=tmp_path / "oversight.db", planted_db=tmp_path / "planted.db"
    )


@pytest.mark.req("REQ-035")
def test_a_tampered_log_gives_no_scores(copy):
    with closing(open_oversight_db(copy.db)) as db, triggers_removed(db):
        db.execute("UPDATE events SET decision = 'reject' WHERE type = 'decided'")
    with pytest.raises(EvidenceError) as error:
        load(copy.db, copy.planted_db)
    page = html.render_failure(error.value.result)
    text = Text(page).text
    assert "so no results are shown" in text
    assert "%" not in text and "Planted errors caught" not in text


@pytest.mark.req("REQ-035")
def test_a_relabelled_item_gives_no_scores(copy):
    with (
        closing(open_planted_db(copy.planted_db)) as db,
        triggers_removed(db, "item_registry"),
    ):
        db.execute(
            "UPDATE item_registry SET kind = 'real', planted_error_id = NULL, "
            "assigned_reviewer = NULL WHERE planted_error_id = 'PE-02'"
        )
    with pytest.raises(EvidenceError):
        load(copy.db, copy.planted_db)


def test_an_exported_head_is_checked(golden):
    head = load(golden.db, golden.planted_db).head
    assert load(golden.db, golden.planted_db, head).head == head
    with pytest.raises(EvidenceError):
        load(golden.db, golden.planted_db, Head(head.event_count + 5, head.head_hash))
    report = build(
        load(golden.db, golden.planted_db, head),
        golden.config,
        golden.planted_db,
        anchored=True,
        now=NOW,
    )
    assert "matches the head hash exported earlier" in Text(html.render(report)).text


def test_loading_changes_nothing(golden):
    before = {p.name: p.read_bytes() for p in (golden.db, golden.planted_db)}
    load(golden.db, golden.planted_db)
    make(golden)
    assert {p.name: p.read_bytes() for p in (golden.db, golden.planted_db)} == before


def test_unreadable_evidence_is_a_store_error(copy):
    with closing(open_planted_db(copy.planted_db)) as db:
        db.execute("DROP TABLE gate_shortfalls")
    with pytest.raises(StoreError, match="gate"):
        build(load(copy.db, copy.planted_db), copy.config, copy.planted_db)


# ----------------------------------------------------------------- the guard's events


def test_executions_and_refusals_reach_the_report(deployment, ov):
    real, planted = submit_until_pair(ov)
    for ticket in (real, planted):
        ov.shown(ticket.token, "r-1")
        ov.decided(ticket.token, "r-1", "approve")
    with pytest.raises(Exception, match="Nothing was executed"):
        ov.execute(real.token, {**real.payload, "description": "changed"}, lambda *a: None)

    def broken(target, payload):
        raise ConnectionError

    with pytest.raises(ConnectionError):
        ov.execute(real.token, real.payload, broken)
    ov.execute(planted.token, planted.payload, broken)
    [third, *_] = ov.submit(item(15))
    ov.shown(third.token, "r-1")
    ov.decided(third.token, "r-1", "approve")
    ov.execute(third.token, third.payload, lambda *a: None)

    projection = load(deployment.db, deployment.planted_db)
    records = [r for r in projection.records if r.decided]
    assert sum(r.executed for r in records) == 1
    assert sum(r.execute_failed for r in records) == 1
    [blocked] = [r for r in records if r.planted]
    assert blocked.blocked_reasons == ("planted",)
    assert [refusal.reason for refusal in projection.refusals] == ["payload_changed"]

    report = build(projection, deployment.config, deployment.planted_db)
    programme = report.queues[0].programme
    assert programme.refusals == {"payload_changed": 1}
    assert programme.failed_executions == 1
    assert "payload changed: 1" in html.render(report)


def test_a_planted_decision_counts_without_execute(deployment, ov):
    _, planted = submit_until_pair(ov)
    ov.shown(planted.token, "r-1")
    ov.decided(planted.token, "r-1", "approve")
    projection = load(deployment.db, deployment.planted_db)
    [record] = [r for r in projection.records if r.planted and r.decided]
    assert record.outcome.value == "miss" and record.first_sight


def test_seeing_it_first_elsewhere_makes_a_later_decision_a_repeat(make):
    deployment = make()
    ov = deployment.open()
    path = sorted((golden_log.DEMO / "planted").glob("*.yaml"))[0]
    imported = ov.planted.import_file(path)
    ov.planted.approve(imported.planted_error_id, "qa-1")
    ov.planted.approve(imported.planted_error_id, "qa-2")
    _, first = submit_until_pair(ov)
    ov.shown(first.token, "r-1")  # r-1 only looks; r-2 decides
    ov.shown(first.token, "r-2")
    ov.decided(first.token, "r-2", "reject")
    _, second = submit_until_pair(ov, start=8)
    ov.shown(second.token, "r-1")
    ov.decided(second.token, "r-1", "reject")
    records = [r for r in load(deployment.db, deployment.planted_db).records if r.planted]
    sight = {r.reviewer: r.first_sight for r in records if r.decided}
    assert sight == {"r-2": True, "r-1": False}


def test_a_report_on_an_empty_deployment(deployment):
    deployment.open()
    projection = load(deployment.db, deployment.planted_db)
    report = build(projection, deployment.config, deployment.planted_db)
    text = Text(html.render(report)).text
    assert "Nothing is outside its limit among the measures that can be judged." in text
    assert "No decisions yet." in text
    assert json.dumps(rows(report))


# ----------------------------------------------------------------- shortages (ADR-010)

NOTE = (
    "Some can be ready while none can be used. A planted error is not used while a copy of it "
    "waits for a decision, or, if your application named the reviewer, for a person who has "
    "already had it. The report does not know which reason applied each time."
)


def one_planted_error(make):
    deployment = make()
    ov = deployment.open()
    imported = ov.planted.import_file(sorted((golden_log.DEMO / "planted").glob("*.yaml"))[0])
    ov.planted.approve(imported.planted_error_id, "qa-1")
    ov.planted.approve(imported.planted_error_id, "qa-2")
    return deployment, ov


def programme_and_page(deployment):
    projection = load(deployment.db, deployment.planted_db)
    report = build(projection, deployment.config, deployment.planted_db)
    return report.queues[0].programme, Text(html.render(report)).text


def submit_until_short(ov, after):
    """Submit items, calling ``after`` on each ticket, until a planted error was due and none
    could be used.
    """
    for number in range(60):
        for ticket in ov.submit(item(number % 20, deviation_id=f"DEV-2027-{number:04d}"), after[0]):
            after[1](ticket)
        if ov.gate_status().shortfalls:
            return
    raise AssertionError("no shortage came about")


def test_the_page_has_no_shortage_note_when_there_was_no_shortage(make):
    deployment, _ = one_planted_error(make)
    programme, page = programme_and_page(deployment)
    assert programme.shortfalls == 0 and "Some can be ready" not in page


def test_a_waiting_copy_causes_a_shortage_while_one_is_ready_and_the_page_says_so(make):
    deployment, ov = one_planted_error(make)
    submit_until_short(ov, (None, lambda ticket: None))  # nothing is ever decided
    programme, page = programme_and_page(deployment)
    assert programme.usable_planted == 1 and programme.shortfalls >= 1
    assert NOTE in page


def test_a_named_reviewer_who_had_it_causes_one_too_and_the_page_says_so(make):
    deployment, ov = one_planted_error(make)

    def decide(ticket):
        ov.shown(ticket.token, "r-1")
        ov.decided(ticket.token, "r-1", "approve")

    submit_until_short(ov, ("r-1", decide))  # every copy is decided: none is waiting
    programme, page = programme_and_page(deployment)
    assert programme.usable_planted == 1 and programme.pending == 0
    assert programme.shortfalls >= 1
    assert NOTE in page


# ----------------------------------------------------------------- who was shown (ADR-012)

FIGURE = "Planted items shown to someone other than the reviewer named for them: "
ADVICE = "If you did not pass work on, check how tickets are routed."
CANNOT_SHOW = "the log's commitment does not cover the reviewer's name"


def routed(deployment, **arguments):
    projection = load(deployment.db, deployment.planted_db)
    report = build(projection, deployment.config, deployment.planted_db, **arguments)
    return report.queues[0].routing, Text(html.render(report)).text


@pytest.mark.req("REQ-066")
def test_nothing_is_counted_when_the_named_reviewer_alone_is_shown_it(deployment, ov):
    real, planted = submit_until_pair(ov, reviewer="r-named")
    for ticket in (real, planted):
        ov.shown(ticket.token, "r-named")
        ov.shown(ticket.token, "r-named")
        ov.decided(ticket.token, "r-named", "reject")
    ov.shown(submit_until_pair(ov, start=10, reviewer="r-named")[0].token, "r-other")  # real
    routing, page = routed(deployment)
    assert (routing.elsewhere, routing.checked) == (0, routing.planted)
    count = routing.planted
    assert FIGURE + f"0 ({count} of {count} planted items could be checked)" in page
    assert ADVICE not in page and CANNOT_SHOW in page
    assert "r-named" not in page and "r-other" not in page


@pytest.mark.req("REQ-066")
def test_an_item_shown_to_someone_else_is_counted_once_decided_or_not(deployment, ov):
    _, planted = submit_until_pair(ov, reviewer="r-named")
    assert routed(deployment)[0].elsewhere == 0  # nobody has been shown it yet
    ov.shown(planted.token, "r-second")
    routing, page = routed(deployment)
    assert routing.elsewhere == 1 and ADVICE in page
    assert "Passing work to a colleague can be right, but each planted error was chosen" in page
    ov.shown(planted.token, "r-third")  # a second other person: still one item
    ov.shown(planted.token, "r-named")  # and the named one seeing it too does not undo it
    assert routed(deployment)[0].elsewhere == 1
    ov.decided(planted.token, "r-named", "reject")
    routing, page = routed(deployment)
    assert routing.elsewhere == 1
    assert FIGURE + "1 (" in page
    assert not any(name in page for name in ("r-named", "r-second", "r-third"))


@pytest.mark.req("REQ-066")
def test_with_no_named_reviewer_it_says_not_checked_and_never_zero(deployment, ov):
    _, planted = submit_until_pair(ov)
    ov.shown(planted.token, "r-1")
    routing, page = routed(deployment)
    assert routing.planted >= 1 and (routing.checked, routing.elsewhere) == (0, None)
    assert FIGURE + "not checked: no reviewer was named" in page
    assert FIGURE + "0" not in page and ADVICE not in page


@pytest.mark.req("REQ-066")
def test_when_only_some_had_a_named_reviewer_it_says_how_many_were_checked(deployment, ov):
    _, first = submit_until_pair(ov)
    ov.shown(first.token, "r-1")
    ov.decided(first.token, "r-1", "reject")
    _, second = submit_until_pair(ov, start=10, reviewer="r-named")
    ov.shown(second.token, "r-1")
    routing, page = routed(deployment)
    assert (routing.checked, routing.elsewhere) == (1, 1) and routing.planted > 1
    assert (
        FIGURE + f"1 (1 of {routing.planted} planted items could be checked; no reviewer was "
        "named for the others)" in page
    )


@pytest.mark.req("REQ-066")
def test_a_voided_planted_error_is_still_counted(make):
    deployment, ov = one_planted_error(make)
    _, planted = submit_until_pair(ov, reviewer="r-named")
    ov.shown(planted.token, "r-other")
    ov.decided(planted.token, "r-other", "approve")
    [(name,)] = [
        tuple(row.values())
        for row in deployment.query("SELECT planted_error_id FROM planted_errors", planted=True)
    ]
    voids = ov.voids()
    voids.request(name, "qa-1", "not_defective", "It was correct after all.", "QA-1")
    voids.confirm(name, "qa-lead")
    projection = load(deployment.db, deployment.planted_db)
    assert [r.voided for r in projection.records if r.planted] == ["not_defective"]
    assert routed(deployment)[0].elsewhere == 1


@pytest.mark.req("REQ-066")
def test_the_figure_covers_the_report_period(make):
    deployment = make()
    clock = SimulatedClock(datetime(2026, 3, 2, 9, tzinfo=timezone.utc))
    ov = deployment.open(clock=clock)
    deployment.load_planted(ov)
    _, early = submit_until_pair(ov, reviewer="r-named")
    ov.shown(early.token, "r-other")
    ov.decided(early.token, "r-other", "reject")
    clock.advance(7 * 24 * 3600)
    since = datetime(2026, 3, 5, tzinfo=timezone.utc)
    routing, page = routed(deployment, since=since)
    assert (routing.planted, routing.elsewhere) == (0, None)
    _, late = submit_until_pair(ov, start=10, reviewer="r-named")
    ov.shown(late.token, "r-named")
    routing, _ = routed(deployment, since=since)
    assert routing.elsewhere == 0 and routing.planted < routed(deployment)[0].planted
    assert routed(deployment)[0].elsewhere == 1


def test_nothing_at_submission_or_review_changes_when_someone_else_is_shown_it(deployment, ov):
    """The figure is for QA afterwards. A refusal or signal at the time, caused only by
    planted items, would show which items are planted.
    """
    real, planted = submit_until_pair(ov, reviewer="r-named")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for ticket in (real, planted):
            assert ov.shown(ticket.token, "r-other") is None
            assert ov.decided(ticket.token, "r-other", "approve") is None
    # The log holds what it would for anyone, for the real item and the planted one alike.
    mine = deployment.query(
        "SELECT type FROM events WHERE reviewer_id = 'r-other' ORDER BY event_id"
    )
    assert [row["type"] for row in mine] == ["shown", "decided"] * 2
    assert deployment.verify().ok


def test_the_csv_table_does_not_carry_the_figure(golden):
    report = make(golden)
    assert [q.routing.elsewhere for q in report.queues] == [0] * len(report.queues)
    metrics = {row["metric"] for row in rows(report)}
    assert "programme_repeats" in metrics
    assert not any("routing" in name or "elsewhere" in name for name in metrics)
