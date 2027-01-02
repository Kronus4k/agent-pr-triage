import gzip
import json
from datetime import UTC, datetime

import duckdb
import numpy as np
import pandas as pd
import pytest
from test_replay_run import frame as invented_frame
from test_replay_run import replay as invented_replay
from test_replay_run import rm

from pr_triage import daily_score as ds
from pr_triage import replay_run as rr

frame, replay = invented_frame, invented_replay  # the fixtures of the replay tests
NOW = datetime(2027, 1, 4, 4, tzinfo=UTC)


@pytest.fixture
def model(frame):
    settings = {"kind": "B", "author_facts": True, "arguments": [0, 7, 50, 20], "limit": 0.4, "rule_limit": 0.3}
    return rm.Locked(json.loads(gzip.decompress(rm.lock(frame, {1}, settings))))


@pytest.fixture
def scored(replay, model):
    base, path, *_ = replay
    with duckdb.connect(str(path), read_only=True) as con:
        return ds.score(ds.read(con, base), model, NOW)


def test_the_scores_are_the_same_as_in_the_replay(replay, model, scored, monkeypatch):
    base, path, *_ = replay
    ids = -np.arange(9001, 9102)
    monkeypatch.setattr(rm.embed, "read", lambda folder: (ids, np.zeros((len(ids), 8), np.float16)))
    monkeypatch.setenv("PR_TRIAGE_DUCKDB", str(path))
    with duckdb.connect(str(path), read_only=True) as con:
        old = rr.read(con, base)
    assert list(scored["pr_id"]) == list(-old["pr_id"])
    assert len(scored) == 41  # the PR without a known opening state has no score
    assert scored["score"].nunique() > 1
    np.testing.assert_array_equal(scored["score"], model.score(old))
    np.testing.assert_array_equal(scored["rule_score"], model.rule(old))
    assert list(scored["at_opening"]) == list(old["at_opening"])
    assert list(scored["flagged"]) == list(model.score(old) >= 0.4)


def test_other_scores_than_in_the_replay_are_found(tmp_path, scored):
    with duckdb.connect() as con:
        con.register("old", scored)
        con.execute(f"COPY (FROM old) TO '{tmp_path}/same.parquet' (FORMAT parquet)")
        con.execute(f"COPY (SELECT * REPLACE (score + 0.01 AS score) FROM old) TO '{tmp_path}/other.parquet' (FORMAT parquet)")
        con.execute(f"COPY (FROM old LIMIT 5) TO '{tmp_path}/fewer.parquet' (FORMAT parquet)")
    ds.compare(scored, tmp_path / "same.parquet")
    for name in ("other", "fewer"):
        with pytest.raises(SystemExit, match="not the same"):
            ds.compare(scored, tmp_path / f"{name}.parquet")


def test_no_ending_is_saved(scored):
    assert set(scored.columns) == set(ds.SCORES)
    assert not {"is_not_merged", "merged_at", "closed_at", "state"} & set(ds.SCORES)


def test_a_saved_score_never_changes(tmp_path, scored):
    file = tmp_path / "daily" / "scores.parquet"
    assert ds.add(file, scored.iloc[:10]) == (10, 10)
    later = scored.assign(score=0.99, scored_at=pd.Timestamp("2027-01-05"))
    assert ds.add(file, later) == (31, 41)
    first = duckdb.sql(f"SELECT count(*) FROM '{file}' WHERE scored_at < TIMESTAMP '2027-01-05' AND score <> 0.99").fetchall()
    assert first == [(10,)]
    assert ds.add(file, later.iloc[:0]) == (0, 41)


def test_a_first_day_without_prs_works(tmp_path, scored):
    assert ds.add(tmp_path / "scores.parquet", scored.iloc[:0]) == (0, 0)


def test_lost_scores_stop_the_job(tmp_path, monkeypatch):
    file = tmp_path / "scores.parquet"
    ds.may_continue("daily", file, NOW)
    ds.may_continue("trial", file, datetime(2027, 1, 9, tzinfo=UTC))
    with pytest.raises(SystemExit, match="missing"):
        ds.may_continue("daily", file, datetime(2027, 1, 5, tzinfo=UTC))
    monkeypatch.setenv("NO_EARLIER_SCORES", "true")
    ds.may_continue("daily", file, datetime(2027, 1, 5, tzinfo=UTC))
    monkeypatch.delenv("NO_EARLIER_SCORES")
    file.touch()
    with pytest.raises(SystemExit, match="over"):
        ds.may_continue("daily", file, datetime(2027, 2, 3, tzinfo=UTC))
    ds.may_continue("daily", file, datetime(2027, 1, 9, tzinfo=UTC))


def test_the_last_hour_waits_for_the_next_day(monkeypatch):
    ends = []

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.moment

    monkeypatch.setattr(ds, "datetime", Clock)
    monkeypatch.setattr(ds, "gather", lambda folder, end: ends.append(end))
    monkeypatch.setattr(ds, "may_continue", lambda *args: None)
    monkeypatch.setattr(ds.sys, "argv", ["x", "collect", "daily"])
    for moment in (NOW, datetime(2027, 2, 2, 4, tzinfo=UTC)):
        Clock.moment = moment
        ds.main()
    assert ends == [datetime(2027, 1, 4, 3, tzinfo=UTC), datetime(2027, 2, 1, tzinfo=UTC)]
    Clock.moment = datetime(2027, 1, 3, 0, 30, tzinfo=UTC)
    with pytest.raises(SystemExit, match="not started"):
        ds.main()


class Cursor:
    """A Snowflake table with these rows."""

    def __init__(self, there, loaded):
        self.there, self.loaded, self.statements = there, loaded, []

    def execute(self, statement):
        self.statements.append(statement)
        return self

    def fetchall(self):
        return self.there

    def fetchone(self):
        return (self.loaded,)


def test_the_store_never_changes_a_score(tmp_path, scored):
    old, new, mixed = (tmp_path / f"{name}.parquet" for name in ("old", "new", "mixed"))
    ds.add(old, scored.iloc[:10])
    there = duckdb.sql(f"SELECT pr_id, score, rule_score, scored_at, model_hash FROM '{old}'").fetchall()
    ds.add(new, scored)
    cursor = Cursor(there, 41)
    ds.store(cursor, new, "trial")
    copy = next(s for s in cursor.statements if s.startswith("COPY"))
    assert all(f'$1:"{column}"' in copy for column in ds.SCORES)
    assert any("DAILY_SCORES_TRIAL CLONE" in s for s in cursor.statements)
    assert not any(" DAILY_SCORES " in s for s in cursor.statements)
    # An older file was used again: 5 scores are the same and the others have a new time.
    ds.add(mixed, scored.iloc[:5])
    ds.add(mixed, scored.assign(scored_at=pd.Timestamp("2027-01-09")))
    cursor = Cursor(there, 41)
    with pytest.raises(SystemExit, match="5 of 10"):
        ds.store(cursor, mixed, "daily")
    assert not any(s.startswith("C") for s in cursor.statements)


def test_files_with_endings_are_not_saved():
    saved = ds.scores_file("daily").parent.parent
    assert saved == ds.ROOT / "data" / "daily"
    assert not ds.prs_folder("daily").is_relative_to(saved)
