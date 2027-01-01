import gzip
import json
from datetime import datetime, timedelta

import duckdb
import numpy as np
import pandas as pd
import pytest
from test_features import invent_prs, run_dbt
from test_train import invent

from pr_triage import replay_model as rm
from pr_triage.features import TEXT_FEATURES
from pr_triage.train import LABEL

GAP = "2025-11-15"


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    folder = tmp_path_factory.mktemp("replay") / "x"
    run_dbt(folder, invent_prs())
    with duckdb.connect(str(folder / "test.duckdb"), read_only=True) as con:
        yield con


def rows(frame):
    return {row[0]: [None if np.isnan(value) else round(value, 9) for value in row[1:]]
            for row in frame[["pr_id", *rm.AUTHOR]].itertuples(index=False)}


def test_the_recount_of_author_history_equals_the_features(database):
    expected = database.execute(f"""SELECT pr_id, {', '.join(rm.AUTHOR)} FROM features.pr_features
        WHERE author_opened IS NOT NULL""").df()
    assert rows(rm.author_history(database, "2025-01-01", "2027-01-01", None)) == rows(expected.astype(float))


def test_the_gap_hides_other_repositories(database):
    gap = datetime.fromisoformat(GAP)
    prs = [(r[0], r[3], r[9], r[6], max(r[7], r[6]) if r[7] else None, r[8]) for r in invent_prs() if r[3] != 900]
    found = rows(rm.author_history(database, "2025-12-01", "2026-06-01", GAP))
    wanted = [p for p in prs if p[3] >= datetime(2025, 12, 1) and p[2] > 5]
    assert len(wanted) == len(found) > 100
    for pr_id, author, repo, opened, _, _ in wanted:
        past = [p for p in prs if p[1] == author and p[3] < opened and (p[2] == repo or p[3] < gap)]
        ended = [p for p in past if p[4] and p[4] < opened and (p[2] == repo or p[4] < gap)]
        recent = [p for p in ended if p[4] + timedelta(days=30) >= opened]

        def share(group):
            return round(sum(p[5] is not None for p in group) / len(group), 9) if group else None
        assert found[pr_id] == [len(past), len(past) - len(ended), share(ended),
                                sum(p[3] + timedelta(days=30) >= opened for p in past), share(recent)]


def test_similar_repositories_follow_the_rules():
    con = duckdb.connect()
    con.execute("""CREATE SCHEMA staging; CREATE TABLE staging.stg_pull_requests(repo_id INT, author_id INT,
        author_is_owner BOOLEAN, is_in_scope BOOLEAN, opened_at TIMESTAMP)""")

    def add(repo, count, people=3, owner=False, first="2025-01-01"):
        con.execute(f"INSERT INTO staging.stg_pull_requests VALUES ({repo}, 1, false, true, '{first}')")
        con.execute(f"""INSERT INTO staging.stg_pull_requests SELECT {repo}, i % {people}, {owner}, true,
            TIMESTAMP '2025-11-20' FROM range({count}) t(i)""")
    add(1, 20)
    add(2, 19)
    add(3, 601)
    add(4, 30, people=2)
    add(5, 30, owner=True)
    add(6, 30, first="2025-10-01")
    con.execute("INSERT INTO staging.stg_pull_requests SELECT 1, 9, true, true, '2025-12-01'")  # later than the check
    assert rm.similar_repositories(con, "2025-12-01") == {1}


@pytest.fixture
def frame(monkeypatch, tmp_path):
    rng = np.random.default_rng(4)
    data = invent(9000)
    data["opened_at"] = pd.Timestamp("2025-06-01") + pd.to_timedelta(rng.integers(0, 214, len(data)), "D")
    for name in TEXT_FEATURES:
        data[name] = rng.integers(0, 5, len(data)).astype(float)
    data["title_kind"] = rng.choice(["fix", "none"], len(data))
    data["pr_id"] = np.arange(len(data))
    data[rm.VECTOR] = np.arange(len(data))
    vectors = rng.normal(size=(len(data), 8))
    vectors[:, 0] += data[LABEL] * 6  # the text says how the PR ends
    monkeypatch.setattr(rm.Model, "vectors", vectors.astype(np.float16))
    monkeypatch.setattr(rm, "TREES", [(7, 50, 20), (7, 50, 40)])
    monkeypatch.setattr(rm, "SIZES", (2,))
    monkeypatch.chdir(tmp_path)
    return data


def periods(frame):
    history = frame[["pr_id", *rm.AUTHOR]].iloc[::2]
    return {name: rm.make_period(frame, dates, history, set(range(30)), {1, 2}) for name, dates in rm.PERIODS.items()}


def test_a_period_shares_no_repository_and_no_time(frame):
    for (learn, check), dates in zip(periods(frame).values(), rm.PERIODS.values(), strict=True):
        assert not set(learn["repo_id"]) & set(check["repo_id"])
        assert not {1, 2} & (set(learn["repo_id"]) | set(check["repo_id"]))
        assert learn["opened_at"].max() < pd.Timestamp(dates[0]) < pd.Timestamp(dates[1]) <= check["opened_at"].min()
        assert check["author_opened"].isna().any()
        assert check["author_opened"].notna().any()


def test_choose_and_lock(frame, tmp_path):
    settings = rm.choose(periods(frame))
    assert settings["kind"] == "C"  # only C can read the text
    assert np.isfinite(settings["limit"])
    assert "nan" not in (tmp_path / "out" / "replay_choice.md").read_text()
    saved = json.loads(gzip.decompress(rm.lock(frame, {1, 2}, settings)))
    assert saved["learned_from"] == (~frame["repo_id"].isin([1, 2])).sum()
    locked = rm.Locked(saved)
    assert (locked.score(frame.iloc[:50]) >= 0).all()
    assert locked.rule(frame.iloc[:50]).shape == (50,)


def test_the_cost_of_the_gap_is_measured(frame):
    report = rm.gap_cost(periods(frame), frame[["pr_id", *rm.AUTHOR]])
    assert "nan" not in report
    assert "| C |" in report


@pytest.mark.parametrize("kind", ["A", "B"])
def test_simple_models_can_be_locked(frame, kind):
    settings = {"kind": kind, "author_facts": False, "arguments": [0, 7, 50, 20], "limit": 0.5, "rule_limit": None}
    saved = json.loads(gzip.decompress(rm.lock(frame, set(), settings)))
    assert not set(rm.AUTHOR) & set(saved["features"])


def entry(october, december, limit=0.5):
    return {"recall": {rm.OCTOBER: october, rm.DECEMBER: december}, "limit": limit}


def test_the_decision_follows_the_plan():
    results = {("A", False): entry(.30, .300), ("A", True): entry(.50, .309),  # December decides: without author facts
               ("B", False): entry(.10, .30), ("B", True): entry(.33, .32),  # with author facts
               ("C", False): entry(.33, .33), ("C", True): entry(.9, .9, float("inf"))}  # never reaches 60%
    assert rm.decide(results) == ("B", True)  # 32.5% is within 1 point of the 33% of C
    assert rm.decide({("A", True): entry(0, 0, float("inf"))}) is None
