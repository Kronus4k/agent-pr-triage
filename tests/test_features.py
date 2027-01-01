"""Build the dbt models on invented PRs and check that no feature can see the future."""
import os
import pathlib
import random
import subprocess
import sys
from datetime import datetime, timedelta

import duckdb
import pytest

from pr_triage.build_local import build
from pr_triage.features import FEATURES

ROOT = pathlib.Path(__file__).resolve().parents[1]
START = datetime(2025, 9, 1)
MOMENT = datetime(2025, 11, 1)
AGENTS = {"OpenAI_Codex": None, "Claude_Code": None, "Copilot": "Copilot", "Devin": "devin-ai-integration[bot]"}


def text(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ") if moment else None


def invent_prs():
    rng = random.Random(7)
    rows = []
    for i in range(1500):
        agent = rng.choice(list(AGENTS))
        person = rng.randint(1, 12)
        repo = rng.randint(1, 20)
        # Full hours create many PRs with the same opening second.
        opened = START + timedelta(hours=rng.randint(0, 24 * 200))
        ended = opened + timedelta(hours=rng.choice([0, 1, 5, 48, 24 * 20, 24 * 70])) if rng.random() < 0.9 else None
        merged = ended if ended and rng.random() < 0.7 else None
        login = AGENTS[agent] or f"Person{person}"
        rows.append([i + 1, i, agent, 900 if AGENTS[agent] else person, login, "closed" if ended else "open",
                     opened, ended, merged, repo, f"https://api.github.com/repos/person{repo}/r{repo}"])
    # Bad data: the merge is dated before the opening. It must not count as earlier history of itself.
    rows.append([5000, 1, "Devin", 900, "devin-ai-integration[bot]", "closed", MOMENT, MOMENT - timedelta(days=1),
                 MOMENT - timedelta(days=1), 99, "https://api.github.com/repos/person1/r99"])
    return rows


def run_dbt(folder, rows):
    folder.mkdir()
    con = duckdb.connect()
    con.execute("""CREATE TABLE t(id BIGINT, "number" BIGINT, agent VARCHAR, user_id BIGINT, "user" VARCHAR,
        state VARCHAR, created_at VARCHAR, closed_at VARCHAR, merged_at VARCHAR, repo_id DOUBLE, repo_url VARCHAR)""")
    con.executemany("INSERT INTO t VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    [[*r[:6], text(r[6]), text(r[7]), text(r[8]), *r[9:]] for r in rows])
    con.execute("""CREATE TABLE repos AS SELECT DISTINCT repo_id::BIGINT id, repo_url url, 'MIT' license, repo_url
        full_name, false is_forked, 'Python' "language", 1 forks, 200 stars FROM t""")
    con.execute("""CREATE TABLE users AS SELECT DISTINCT user_id::DOUBLE id, "user" login,
        '2020-01-01T00:00:00Z' created_at FROM t""")
    queries = {"all_pull_request": "FROM t", "pull_request": "FROM t WHERE repo_id > 5", "repository": "FROM repos",
               "all_user": "FROM users"}
    files = {}
    for table, query in queries.items():
        files[table] = str(folder / f"{table}.parquet")
        con.execute(f"COPY ({query}) TO '{files[table]}' (FORMAT parquet)")
    database = folder / "test.duckdb"
    build(database, files)
    subprocess.run([pathlib.Path(sys.executable).parent / "dbt", "build", "--project-dir", ROOT / "dbt",
                    "--profiles-dir", ROOT / "dbt", "--target-path", folder / "target", "--log-path", folder],
                   env=os.environ | {"PR_TRIAGE_DUCKDB": str(database)}, check=True)
    with duckdb.connect(str(database), read_only=True) as result:
        columns = ", ".join(FEATURES)
        return {row[0]: row[1:] for row in result.execute(
            f"SELECT pr_id, opened_at, is_not_merged, {columns} FROM features.pr_features").fetchall()}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return run_dbt(tmp_path_factory.mktemp("a") / "x", invent_prs())


def test_the_future_cannot_change_a_feature(built, tmp_path):
    """Change everything after one moment. Features of PRs that opened until then must stay the same."""
    changed = []
    for row in invent_prs():
        pr_id, opened, ended, merged = row[0], row[6], row[7], row[8]
        if opened >= MOMENT and pr_id % 2 and pr_id != 5000:
            continue  # remove half of the later PRs
        if opened < MOMENT and (ended is None or ended >= MOMENT):
            # turn a later merge into a rejection and a later rejection or open PR into a merge
            ended = MOMENT + timedelta(days=3)
            merged = None if merged else ended
        changed.append([*row[:7], ended, merged, *row[9:]])
    after = run_dbt(tmp_path / "y", changed)
    before = {pr: values for pr, values in built.items() if values[0] <= MOMENT}
    assert len(before) > 200
    endings_changed = 0
    for pr, values in before.items():
        if values[0] == MOMENT and pr % 2 and pr != 5000:
            continue
        assert after[pr][2:] == values[2:], pr
        endings_changed += after[pr][1] != values[1]
    assert endings_changed > 10  # the test changed real endings


def test_the_label(built):
    for pr_id, _, _, _, _, _, opened, _, merged, *_ in invent_prs():
        if pr_id not in built:
            continue
        known = opened + timedelta(days=60) <= datetime(2026, 4, 1)
        expected = int(merged is None or merged > opened + timedelta(days=60)) if known else None
        assert built[pr_id][1] == expected


def test_a_pr_does_not_count_itself(built):
    values = dict(zip(FEATURES, built[5000][2:], strict=True))
    assert values["repo_opened"] == 0
    assert values["repo_merged_share"] is None


def test_every_feature_has_a_reason():
    from pr_triage.features import feature_reasons

    assert len(FEATURES) == 28
    assert all(len(reason) > 20 for reason in feature_reasons().values())
