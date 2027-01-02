import json
import re
from datetime import UTC, datetime, timedelta

import duckdb
import pytest

from pr_triage import replay_collect as rc

FOOTER = "x\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)"
REPO = rc.Repository("a/b", "a/b", 7)
START, END = datetime(2026, 2, 1, tzinfo=UTC), datetime(2026, 11, 3, tzinfo=UTC)


def pr(number=1, **changes):
    return {"fullDatabaseId": str(3_000_000_000 + number), "number": number, "createdAt": "2026-09-10T10:00:00Z",
            "closedAt": None, "mergedAt": None, "state": "OPEN", "title": "t", "body": "b", "isDraft": False,
            "headRefName": "codex/x", "repository": {"databaseId": 7},
            "author": {"__typename": "User", "login": "Ann", "databaseId": 5, "createdAt": "2020-01-01T00:00:00Z"},
            "userContentEdits": {"totalCount": 0, "nodes": []}, "events": {"filteredCount": 0, "nodes": []}} | changes


def bot(login):
    return {"__typename": "Bot", "login": login, "databaseId": 9}


@pytest.mark.parametrize("changes, agent", [
    ({}, "OpenAI_Codex"),
    ({"headRefName": "cursor/x", "body": FOOTER}, "Cursor"),
    ({"headRefName": "main"}, None),
    ({"headRefName": "main", "body": FOOTER}, "Claude_Code"),
    ({"headRefName": "main", "body": "Co-authored-by: Claude Opus <x>"}, "Claude_Code"),
    ({"headRefName": "main", "body": "Generated with Claude Code"}, "Claude_Code"),
    ({"headRefName": "main", "body": "We use Claude Code here"}, None),
    ({"headRefName": "main", "author": bot("claude")}, "Claude_Code"),
    ({"headRefName": "copilot/x", "author": bot("copilot-swe-agent")}, "Copilot"),
    ({"headRefName": "copilot/x"}, None),  # a person with such a branch is not the agent
    ({"headRefName": "devin/x", "author": bot("devin-ai-integration")}, "Devin"),
    ({"headRefName": "x", "author": bot("google-labs-jules")}, "Google_Jules"),
    ({"headRefName": "x", "author": None}, None)])
def test_the_agent_follows_the_rules_of_the_dataset(changes, agent):
    changed = pr(**changes)
    assert rc.agent_of(changed, changed["body"]) == agent


def test_names_are_written_as_in_the_dataset():
    assert rc.login_of(pr(author=bot("copilot-swe-agent"))) == "Copilot"
    assert rc.login_of(pr(author=bot("devin-ai-integration"))) == "devin-ai-integration[bot]"
    assert rc.login_of(pr(author=None)) == "ghost"


def test_an_agent_line_that_came_later_is_not_known_at_opening():
    edits = {"totalCount": 1, "nodes": [{"editedAt": "2026-09-10T10:00:20Z", "diff": "first"}]}
    row = dict(zip(rc.COLUMNS, rc.to_row(pr(headRefName="x", body=FOOTER, userContentEdits=edits), REPO, "now"), strict=True))
    assert (row["agent"], row["agent_at_opening"], row["first_body"]) == ("Claude_Code", None, "first")


class GitHub:
    """A small copy of the search. It shows at most 1,000 results, as GitHub does."""

    def __init__(self, prs):
        self.prs, self.failures = prs, 0

    def find(self, text):
        start, end = (datetime.fromisoformat(t) for t in re.search(r"created:(\S+)\.\.(\S+) sort:created-asc$", text).groups())
        if "head:codex/" not in text:
            return []
        return [p for p in self.prs if start <= datetime.fromisoformat(p["createdAt"]) <= end]

    def __call__(self, query, budget):
        answers = {}
        for name, text, first, after in re.findall(
                r'(\w+): search\(type: ISSUE, query: ("(?:[^"\\]|\\.)*"), first: (\d+),?(?: after: "(\d+)")?', query):
            found, at, size = self.find(json.loads(text)), int(after or 0), int(first)
            if size == rc.PAGE and at == 50 and self.failures < 2:
                self.failures += 1
                return None  # this page is too much work for GitHub
            answers[name] = {"issueCount": len(found), "nodes": found[:1000][at:at + size],
                             "pageInfo": {"hasNextPage": at + size < min(len(found), 1000), "endCursor": str(at + size)}}
        return {"data": answers}


class Budget:
    cost = 0


def many(number):
    return [pr(i, createdAt=f"{START + timedelta(hours=i):%Y-%m-%dT%H:%M:%SZ}") for i in range(number)]


def test_every_pr_is_found_once(monkeypatch):
    monkeypatch.setattr(rc, "ask", GitHub(many(2500)))
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    result = rc.collect([REPO], START, END, Budget())
    assert len(result.rows) == 2500 == result.counts["search results"]
    assert not rc.too_many_missing(result)


def test_the_end_day_is_not_included(monkeypatch):
    prs = [pr(1, createdAt="2026-11-02T23:59:59Z"), pr(2, createdAt="2026-11-03T00:00:00Z")]
    monkeypatch.setattr(rc, "ask", GitHub(prs))
    assert [r[1] for r in rc.collect([REPO], START, END, Budget()).rows.values()] == [1]


def test_a_pr_that_github_hides_is_counted(monkeypatch):
    class Repeats(GitHub):
        def __call__(self, query, budget):
            answer = super().__call__(query, budget)
            for part in (answer or {"data": {}})["data"].values():
                part["nodes"] = [None if p["number"] % 10 == 0 else p for p in part["nodes"]]
            return answer
    monkeypatch.setattr(rc, "ask", Repeats(many(100)))
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    result = rc.collect([REPO], START, END, Budget())
    assert (len(result.rows), result.missing[7]) == (90, 10)
    assert rc.too_many_missing(result)


def test_only_a_clear_answer_removes_a_repository(monkeypatch):
    def github(kind):
        good = {"databaseId": 7, "nameWithOwner": "New/b", "isArchived": False}
        return lambda query, budget: {"data": {"r0": good, "r1": None, "r2": good},
                                      "errors": [{"path": ["r1"], "type": kind}]}
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    monkeypatch.setattr(rc, "ask", github("NOT_FOUND"))
    found, counts = rc.find_repositories(["a/b", "gone/x", "c/d"], {"a/b": 7, "gone/x": 1, "c/d": 8}, Budget())
    assert found == [rc.Repository("a/b", "New/b", 7)]
    assert dict(counts) == {"archived": 0, "moved": 1, "not found": 1, "another repository": 1}
    monkeypatch.setattr(rc, "ask", github("TIMEOUT"))
    with pytest.raises(SystemExit):
        rc.find_repositories(["a/b", "gone/x", "c/d"], {}, Budget())


def test_no_answer_stops_the_run(monkeypatch):
    monkeypatch.setattr(rc, "ask", lambda query, budget: {"data": {"a": None}, "errors": [{}]})
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit):
        rc.collect([REPO], START, END, Budget())


def test_nothing_starts_before_the_lock_and_the_full_window(monkeypatch, tmp_path):
    monkeypatch.setattr(rc, "LOCKED", tmp_path / "model")
    assert "not locked" in rc.may_start("1", datetime(2027, 1, 5, tzinfo=UTC))
    (tmp_path / "model").write_text("x")
    assert "2027-01-02" in rc.may_start("1", datetime(2027, 1, 1, 23, tzinfo=UTC))
    assert rc.may_start("1", datetime(2027, 1, 2, tzinfo=UTC)) is None
    assert [rc.dataset_cutoff(r) for r in "12"] == ["2027-01-02 00:00:00", "2027-02-04 00:00:00"]
    assert "2027-02-04" in rc.may_start("2", datetime(2027, 2, 3, 23, tzinfo=UTC))


def test_later_endings_and_the_comparison(monkeypatch, tmp_path, capsys):
    con = duckdb.connect()
    con.execute("""CREATE TABLE pull_request_file AS SELECT 1 id, 7.0 repo_id, 11 number, 'Devin' agent,
        '2026-01-01T00:00:00Z' created_at, NULL::VARCHAR closed_at, NULL::VARCHAR merged_at
        UNION ALL SELECT 2, 7, 12, 'Devin', '2026-01-02T00:00:00Z', NULL, NULL
        UNION ALL SELECT 3, 8, 13, 'Devin', '2026-01-02T00:00:00Z', NULL, NULL
        UNION ALL SELECT 3000000001, 7, 1, 'Cursor', '2026-02-02T00:00:00Z', NULL, NULL""")
    answer = {"p0": {"pullRequest": {"createdAt": "2026-01-01T00:00:00Z", "closedAt": "c", "mergedAt": "m"}},
              "p1": {"pullRequest": {"createdAt": "2025-01-01T00:00:00Z", "closedAt": "c", "mergedAt": None}}}
    monkeypatch.setattr(rc, "ask", lambda query, budget: {"data": answer})
    assert rc.later_endings(con, [REPO], {3000000001}, Budget()) == [(1, "c", "m")]
    rc.save([rc.to_row(pr(1, createdAt="2026-02-02T00:00:00Z"), REPO, "now")], str(tmp_path / "x"), rc.COLUMNS)
    rc.compare_sources(con, str(tmp_path / "x"), [REPO])
    assert "dataset Cursor | ours OpenAI_Codex | 1 | other opening time 0" in capsys.readouterr().out
