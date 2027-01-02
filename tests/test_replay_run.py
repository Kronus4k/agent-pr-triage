import gzip
import json
import os
import pathlib
import shutil
import subprocess
import sys
from datetime import datetime, timedelta

import duckdb
import numpy as np
import pandas as pd
import pytest
from test_features import ROOT, invent_prs, run_dbt
from test_replay_model import frame as invented_frame
from test_replay_model import rm

from pr_triage import replay_run as rr
from pr_triage.features import FEATURES
from pr_triage.replay_collect import COLUMNS, ENDINGS, REPLAYS, save
from pr_triage.train import LABEL

frame = invented_frame  # the fixture of the model tests
DAY = datetime(2026, 9, 4)


def new_pr(pr_id, days, merged_after=None, **changes):
    opened = DAY + timedelta(days=days)
    merged = f"{opened + timedelta(days=merged_after):%Y-%m-%dT%H:%M:%SZ}" if merged_after is not None else None
    row = {"id": pr_id, "number": pr_id, "agent": "Claude_Code", "user_id": 77, "user": "New", "repo_id": 7,
           "state": "closed" if merged else "open", "created_at": f"{opened:%Y-%m-%dT%H:%M:%SZ}", "closed_at": merged,
           "merged_at": merged, "repo_url": "https://api.github.com/repos/person7/r7",
           "account_created_at": "2024-01-01T00:00:00Z", "agent_at_opening": "Claude_Code", "first_title": "fix: a",
           "first_body": "text", "first_draft": False, "read_at": "now"} | changes
    return tuple(row[name] for name in COLUMNS)


@pytest.fixture(scope="module")
def replay(tmp_path_factory):
    """The invented dataset plus 40 PRs in the replay period and one in the months before it."""
    base = tmp_path_factory.mktemp("run")
    run_dbt(base / "x", invent_prs())
    path = base / "test.duckdb"
    shutil.copy(base / "x" / "test.duckdb", path)
    old = next(r for r in invent_prs() if r[7] is None and r[9] == 7)
    rows = [new_pr(9000, -60, 1), new_pr(9500, -1, 0, number=old[1], user_id=old[3], user=old[4],
                                         created_at=f"{old[6]:%Y-%m-%dT%H:%M:%SZ}")]  # the same PR with another id
    rows += [new_pr(9001 + i, i, 1 if i % 2 else (61 if i % 4 else None)) for i in range(40)]
    rows.append(new_pr(3, -70, user_id=78))  # PR 3 of the dataset is another PR with the same id by chance
    rows += [new_pr(9100, 5, agent_at_opening=None), new_pr(9101, 6, first_title=None, agent_at_opening=None)]
    save(rows, str(base / "prs.parquet"), COLUMNS)
    open_pr = next(r for r in invent_prs() if r[7] is None and r[9] == 8)
    save([(open_pr[0], "2026-08-01T00:00:00Z", None)], str(base / "endings.parquet"), ENDINGS)
    with duckdb.connect(str(path)) as con:
        before = con.execute("SELECT count(*) FROM raw.all_pull_request").fetchone()[0]
        rr.prepare(con, base, REPLAYS["1"])
        assert con.execute("SELECT count(*) FROM raw.all_pull_request").fetchone()[0] == before + len(rows) - 1
        assert con.execute("SELECT count(*) FROM raw.all_pull_request WHERE abs(id) = 3").fetchone()[0] == 2
    subprocess.run([pathlib.Path(sys.executable).parent / "dbt", "build", "--project-dir", ROOT / "dbt", "--profiles-dir", ROOT / "dbt",
                    "--target-path", base / "target", "--log-path", base,
                    "--vars", json.dumps({"dataset_cutoff": "2027-01-02 00:00:00"})],
                   env=os.environ | {"PR_TRIAGE_DUCKDB": str(path)}, check=True)
    return base, path, old[0], open_pr[0]


def test_the_new_answers_become_features_and_labels(replay):
    _, path, old, open_pr = replay
    with duckdb.connect(str(path), read_only=True) as con:
        rows = {r[0]: r[1:] for r in con.execute(
            f"SELECT abs(pr_id), author_opened, author_merged_share, {LABEL}, label_is_known FROM features.pr_features").fetchall()}
        ended = con.execute("SELECT closed_at, merged_at FROM raw.all_pull_request WHERE id = ?", [open_pr]).fetchone()
    assert rows[9000][0] == 0  # the first PR of this author
    assert rows[9001][0] == 1  # PR 9000
    assert rows[9001][1] == 1.0
    assert rows[9003][2] == 1  # merged after 61 days
    assert (rows[9002][2], rows[9001][2], rows[9040][3]) == (0, 1, True)
    assert ended == ("2026-08-01T00:00:00Z", None)
    assert old not in rows
    assert 9500 in rows


def test_the_whole_measurement(replay, frame, monkeypatch, tmp_path):
    base, path, *_ = replay
    settings = {"kind": "C", "author_facts": False, "arguments": [2, 7, 50, 20], "limit": 0.0, "rule_limit": None}
    model = rm.Locked(json.loads(gzip.decompress(rm.lock(frame, {1}, settings))))
    ids = -np.arange(9001, 9102)
    monkeypatch.setattr(rm.embed, "read", lambda folder: (ids, np.zeros((len(ids), 8), np.float16)))
    monkeypatch.setenv("PR_TRIAGE_DUCKDB", str(path))
    monkeypatch.setattr(rr, "read_locked", lambda: model)
    monkeypatch.setattr(rr, "folder", lambda name: base)
    monkeypatch.setattr(rr, "DRAWS", 20)
    with duckdb.connect(str(path), read_only=True) as con:
        rr.measure(con, "1")
    text = (tmp_path / "out" / "replay_1.md").read_text()
    assert "40 PRs in 1 repositories" in text
    assert "1 more PRs got their agent line after opening" in text
    assert "1 PRs are left out, because their opening state is not known. 100.0% of them were not merged." in text
    assert "New" not in text
    scores = duckdb.sql(f"SELECT count(*), count(*) FILTER (at_opening), bool_and(flagged), min(pr_id) FROM '{base}/scores.parquet'")
    assert scores.fetchall() == [(41, 40, True, 9001)]


def test_a_pr_that_is_there_twice_stops_the_run():
    con = duckdb.connect()
    con.execute("""CREATE TABLE new AS SELECT 1 repo_id; CREATE SCHEMA raw;
        CREATE TABLE raw.all_pull_request AS SELECT * FROM (VALUES (10, 1, 5), (11, 1, 5)) t(id, repo_id, "number")""")
    with pytest.raises(SystemExit, match="1 PRs are twice"):
        rr.check_once(con)


def test_other_authors_stop_the_run():
    con = duckdb.connect()
    con.execute("""CREATE SCHEMA raw; CREATE TABLE new AS SELECT 9 id, 1 repo_id, 5 "number", 'Devin' agent, 2 user_id, 'b' "user",
            '2026-02-02T00:00:00Z' created_at, '2020' account_created_at;
        CREATE TABLE raw.all_pull_request AS SELECT * REPLACE (3 AS user_id) FROM new""")
    with pytest.raises(SystemExit, match="authors"):
        rr.check_sources(con)


def test_the_rule_for_success():
    assert rr.verdict(0.60, 0.01, 0.01) == "reached"
    assert rr.verdict(0.60, -0.01, 0.01) == rr.verdict(0.60, 0.01, 0.0) == "partly reached"
    assert rr.verdict(0.59, 0.01, 0.01) == rr.verdict(0.9, 0.0, 0.0) == "not reached"
    assert rr.verdict(None, 0.1, 0.1) == rr.verdict(0.9, float("nan"), float("nan")) == "not reached"


def test_the_ranges_use_whole_repositories():
    label, groups = np.array([1, 1, 0, 0]), np.array([1, 1, 2, 2])
    samples = rr.draw(label, groups, {"m": np.array([1.0, 1.0, 1.0, 0.0])}, {"m": 0.5}, 200)
    assert set(np.round(samples["m"]["precision"][~np.isnan(samples["m"]["precision"])], 3)) == {0.0, 0.667, 1.0}


def test_the_feature_list_is_part_of_the_lock(frame):
    settings = {"kind": "A", "author_facts": True, "arguments": [0, 7, 50, 20], "limit": 0.5, "rule_limit": 0.5}
    saved = json.loads(gzip.decompress(rm.lock(frame, set(), settings)))
    assert saved["features"] == FEATURES
    with pytest.raises(SystemExit):
        rm.Locked(saved | {"features": FEATURES[1:]})
    assert isinstance(pd.Timestamp(saved["last_opened"]), pd.Timestamp)
