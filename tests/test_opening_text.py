import json
import time

import duckdb
import pytest

from pr_triage import opening_text as ot

OPENED = "2025-10-01T10:00:00Z"
ROW = (1, "a/b", 5, OPENED)


def event(kind, **values):
    return {"__typename": kind, **values}


def pr(events=(), count=None, **changes):
    base = {"createdAt": OPENED, "title": "now", "body": "now", "isDraft": False,
            "userContentEdits": {"totalCount": 0, "nodes": []},
            "events": {"filteredCount": len(events) if count is None else count, "nodes": list(events)}}
    return base | changes


def test_an_unchanged_pr_is_its_own_first_version():
    assert ot.opening_state(pr()) == ("now", "now", False)
    assert ot.opening_state(pr(isDraft=True))[2] is True


def test_the_first_events_show_the_state_before_them():
    events = [event("ReadyForReviewEvent"), event("RenamedTitleEvent", previousTitle="first"),
              event("ConvertToDraftEvent"), event("RenamedTitleEvent", previousTitle="second")]
    assert ot.opening_state(pr(events, isDraft=True)) == ("first", "now", True)
    assert ot.opening_state(pr([event("ConvertToDraftEvent")], isDraft=True))[2] is False


def test_a_missing_event_makes_the_answer_unknown():
    renames = [event("RenamedTitleEvent", previousTitle="first")]
    assert ot.opening_state(pr(renames, count=30)) == ("first", "now", None)
    assert ot.opening_state(pr([None, *renames])) == (None, "now", None)
    assert ot.read_answer(ROW, pr(renames, count=30), None) == (1, "unknown", None, None, None)


def test_an_answer_for_another_pr_is_not_used():
    assert ot.read_answer(ROW, pr(createdAt="2026-10-01T10:00:00Z"), None)[1] == "other PR"
    assert ot.read_answer(ROW, None, "NOT_FOUND")[1] == "not found"
    assert ot.read_answer(ROW, None, "SOMETHING")[1] == "no answer"


@pytest.fixture
def github(monkeypatch):
    """A small copy of GitHub. Queries with more than 10 PRs fail. PR 13 is gone. PR 7 never answers."""
    queries = []

    def ask(query, budget):
        queries.append(query)
        numbers = [int(part.split(")")[0]) for part in query.split("number: ")[1:]]
        if len(numbers) > 10:
            return None
        data, errors = {}, []
        for i, number in enumerate(numbers):
            data[f"p{i}"] = {"pullRequest": pr(title=f"t{number}") if number not in (7, 13) else None}
            if number == 13:
                errors.append({"type": "NOT_FOUND", "path": [f"p{i}", "pullRequest"]})
        return {"data": data, "errors": errors}

    monkeypatch.setattr(ot, "ask", ask)
    return queries


def test_collect_splits_saves_and_continues(github, tmp_path):
    rows = [(n, "a/b", n, OPENED) for n in range(1, 101)]
    budget = ot.Budget(time.time() + 60)
    counts = ot.collect(rows[:60], tmp_path, budget)
    assert counts == {"found": 58, "not found": 1, "no answer": 1}
    github.clear()
    counts = ot.collect(rows, tmp_path, budget)
    assert counts == {"found": 40, "no answer": 1}  # only PR 7 is asked again
    saved = duckdb.sql(f"SELECT pr_id, title FROM '{tmp_path}/part-*.parquet' WHERE status = 'found'").fetchall()
    assert len(saved) == 98
    assert all(title == f"t{pr_id}" for pr_id, title in saved)


def test_the_budget_stops_at_the_hourly_limit():
    budget = ot.Budget(time.time() + 60)
    budget.spent({"cost": 1, "remaining": 500, "resetAt": "2099-01-01T00:00:00Z"})
    assert budget.wait()
    budget.spent({"cost": 1, "remaining": 3, "resetAt": "2099-01-01T00:00:00Z"})
    assert not budget.wait()  # the next hour starts after the end of this run
    assert budget.cost == 2


def test_names_are_sent_as_text(github, tmp_path):
    ot.read_batch([(1, 'a"b/c', 1, OPENED)], ot.Budget(time.time() + 60))
    assert f"owner: {json.dumps('a' + chr(34) + 'b')}" in github[0]


def test_a_partial_answer_is_asked_again():
    assert ot.read_answer(ROW, pr(userContentEdits=None), "SERVICE_ERROR")[1] == "no answer"
    assert ot.opening_state(pr() | {"events": None}) == (None, "now", None)
    assert ot.opening_state(pr([event("RenamedTitleEvent")]))[0] is None


def test_a_dropped_connection_gives_no_answer(monkeypatch):
    def broken(*_, **__):
        raise ot.http.client.IncompleteRead(b"")

    monkeypatch.setenv("GITHUB_TOKEN", "x")
    monkeypatch.setattr(ot.urllib.request, "urlopen", broken)
    monkeypatch.setattr(ot.time, "sleep", lambda _: None)
    assert ot.ask("query", ot.Budget(time.time() + 60)) is None


def test_the_report_shows_no_ending_from_the_test_period(tmp_path, capfd):
    ot.save(tmp_path, [(1, "found", "a", "b", True), (2, "found", "a", "b", False)])
    with duckdb.connect() as con:
        con.execute("CREATE TABLE raw_prs(id INT, repo_url VARCHAR, number INT, created_at VARCHAR, merged_at VARCHAR, agent VARCHAR)")
        con.execute("""INSERT INTO raw_prs VALUES (1, 'x/repos/a/b', 1, '2026-01-05T00:00:00Z', NULL, 'late'),
            (2, 'x/repos/a/b', 2, '2025-10-05T00:00:00Z', NULL, 'early')""")
        ot.prepare(con, "raw_prs")
        assert con.execute("SELECT not_merged FROM wanted ORDER BY pr_id").fetchall() == [(None,), (True,)]
        ot.report(con, tmp_path)
        ot.report(con, tmp_path / "empty")


def test_the_periods_cover_each_day_once():
    con = duckdb.connect()
    con.execute("""CREATE TABLE days AS SELECT unnest(generate_series(TIMESTAMP '2025-01-01', TIMESTAMP '2026-01-30 12:00',
        INTERVAL 12 HOUR)) opened""")
    parts = " + ".join(f"({rule})::INT" for rule in ot.PERIODS.values())
    assert con.execute(f"SELECT min({parts}), max({parts}) FROM days").fetchone() == (1, 1)
