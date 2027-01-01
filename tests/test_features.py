"""Build the dbt models on invented PRs and check that no feature can see the future."""
import math
import os
import pathlib
import random
import subprocess
import sys
from datetime import datetime, timedelta

import duckdb
import pytest

from pr_triage.build_local import add_opening_texts, build
from pr_triage.features import FEATURES, TEXT_FEATURES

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


# Title, text, draft, then the facts that must come out. All other facts must be 0 or "none".
TEXTS = [
    ("feat(api)!: add login", "## Why\nFixes #12\n\n### Tests\n- [x] unit test\n- [ ] docs\n* [X] lint", False,
     {"title_kind": "feat", "text_headings": 2, "text_open_tasks": 1, "text_done_tasks": 2, "text_closes_issue": 1,
      "text_names_tests": 1}),
    ("[WIP] Add login", "I am starting on this.", True, {"opened_as_draft": 1, "title_says_unfinished": 1}),
    ("Bump lodash from 4.1 to 4.2", "See https://a.b/c and http://d.e\n```js\nx\n```", False,
     {"title_is_version_update": 1, "text_links": 2, "text_code_marks": 2}),
    ("ABC-12 Fixture for the latest draft", "Breaking change. ![image](x) latest, prefixes #3", False,
     {"title_has_ticket": 1, "text_names_breaking_change": 1, "text_has_image": 1}),
    ("bugfix: crash", "", False, {"title_kind": "fix"}),
    ("Wipe the cache", "Resolves: owner/repo#7", False, {"text_closes_issue": 1}),
    ("Fix #7", "closes https://github.com/a/b/issues/7", False,
     {"title_has_ticket": 1, "text_closes_issue": 1, "text_links": 1}),
    ("Upgrade to React 19", "## Testing\n```\n# a comment\n```\nran it", False,
     {"title_is_version_update": 1, "text_headings": 1, "text_names_tests": 1, "text_code_marks": 2}),
    ("Update dependency eslint to ^9.1.0", "No breaking changes\n- [ ] Breaking change", False,
     {"title_is_version_update": 1, "text_open_tasks": 1}),
    ("Update button to 3 columns", "<!-- Closes #123 - old -->", False, {}),
    ("Fix UTF-8 decoding for GPT-5", "**Fixes:** #12", False, {"text_closes_issue": 1}),
    ("[codex] fix: a", "x", False, {"title_kind": "fix"}),
    ("✨ feat: b", "x", False, {"title_kind": "feat"}),
    ("Draft release notes generator", "x", False, {}),
    ("Draft: new page", "x", False, {"title_says_unfinished": 1}),
]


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
    (folder / "opening").mkdir()
    con.execute("CREATE TABLE o(pr_id BIGINT, status VARCHAR, title VARCHAR, body VARCHAR, is_draft BOOLEAN)")
    con.executemany("INSERT INTO o VALUES (?,'found',?,?,?)", [[i + 1, *t[:3]] for i, t in enumerate(TEXTS)])
    con.execute("INSERT INTO o(pr_id, status) VALUES (900, 'not found')")
    con.execute(f"COPY o TO '{folder}/opening/part-1.parquet' (FORMAT parquet)")
    add_opening_texts(database, folder / "opening")
    subprocess.run([pathlib.Path(sys.executable).parent / "dbt", "build", "--project-dir", ROOT / "dbt",
                    "--profiles-dir", ROOT / "dbt", "--target-path", folder / "target", "--log-path", folder],
                   env=os.environ | {"PR_TRIAGE_DUCKDB": str(database)}, check=True)
    with duckdb.connect(str(database), read_only=True) as result:
        columns = ", ".join(FEATURES)
        facts = result.execute(f"SELECT pr_id, {', '.join(TEXT_FEATURES)} FROM features.pr_text_features").fetchall()
        check_texts({row[0]: dict(zip(TEXT_FEATURES, row[1:], strict=True)) for row in facts})
        return {row[0]: row[1:] for row in result.execute(
            f"SELECT pr_id, opened_at, is_not_merged, {columns} FROM features.pr_features").fetchall()}


def check_texts(facts):
    assert set(facts) == set(range(1, len(TEXTS) + 1))  # a PR without a known opening has no row
    for i, (title, body, _, expected) in enumerate(TEXTS):
        empty = dict.fromkeys(TEXT_FEATURES, 0) | {"title_kind": "none"}
        assert facts[i + 1] == empty | {"title_length": len(title), "text_length": len(body)} | expected, title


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
    assert len(TEXT_FEATURES) == 16
    for model in ("pr_features", "pr_text_features"):
        assert all(len(reason) > 20 for reason in feature_reasons(model).values())


GROUPS = {"repo": lambda r: r[9], "author": lambda r: r[3], "author_repo": lambda r: (r[3], r[9]),
          "agent_repo": lambda r: (r[2], r[9])}


def count_again(rows, row, group):
    """The same history in plain Python. Looks at every other PR, strictly before the opening second."""
    now, month = row[6], row[6] - timedelta(days=30)
    earlier = [r for r in rows if GROUPS[group](r) == GROUPS[group](row) and r[6] < now]
    # An ending before the opening counts from the opening.
    ended = [(max(r[7], r[6]), r) for r in earlier if r[7] and max(r[7], r[6]) < now]
    recent = [r for end, r in ended if end >= month]
    merged = [(end, r) for end, r in ended if r[8]]

    def share(items):
        return sum(r[8] is not None for r in items) / len(items) if items else None

    def days(moment):
        return (now - moment).total_seconds() / 86400

    hours = [math.log(1 + (end - r[6]).total_seconds() / 3600) for end, r in merged]
    return {
        "opened": len(earlier), "still_open": len(earlier) - len(ended), "merged_share": share([r for _, r in ended]),
        "opened_30d": sum(r[6] >= month for r in earlier), "merged_share_30d": share(recent),
        "log_hours_to_merge": sum(hours) / len(hours) if hours else None,
        "days_since_first": days(min(r[6] for r in earlier)) if earlier else None,
        "days_since_last": days(max(r[6] for r in earlier)) if earlier else None,
    }


def test_every_history_feature_equals_a_plain_count(built):
    rows = invent_prs()
    checked = set()
    shared_seconds = 0
    for row in rows:
        if row[0] not in built:
            continue
        values = dict(zip(FEATURES, built[row[0]][2:], strict=True))
        shared_seconds += sum(r[6] == row[6] and r[9] == row[9] for r in rows) > 1
        for group in GROUPS:
            is_bot = AGENTS[row[2]] is not None
            expected = count_again(rows, row, group)
            for name, value in expected.items():
                feature = f"{group}_{name}"
                if feature not in values:
                    continue
                if is_bot and group.startswith("author"):
                    value = None  # a bot account says nothing about the person
                checked.add(feature)
                assert values[feature] == pytest.approx(value, abs=1e-5), (row[0], feature)
    assert checked == {f for f in FEATURES if f.startswith(("repo_", "author_repo_", "agent_repo_", "author_"))
                       } - {"repo_language", "repo_is_fork", "author_is_bot", "author_is_owner", "author_account_days"}
    assert shared_seconds > 20  # several PRs of one repository open in the same second
