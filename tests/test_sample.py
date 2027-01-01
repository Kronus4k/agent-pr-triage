import duckdb
import pytest

from pr_triage.make_sample import make


@pytest.fixture
def files(tmp_path):
    con = duckdb.connect()
    con.execute("""CREATE TABLE p AS SELECT 900000 + i id, 5000 + i % 30 * 3 "number", 'Devin' agent, 70000 + i % 7 user_id,
        CASE i % 7 WHEN 0 THEN 'devin-ai-integration[bot]' WHEN 6 THEN 'RealPerson-helper[bot]' ELSE 'RealPerson' || i % 7 END "user", 'closed' state,
        strftime(TIMESTAMP '2025-09-01 10:11:12' + to_hours(i::INT), '%Y-%m-%dT%H:%M:%SZ') created_at,
        strftime(TIMESTAMP '2025-09-02 10:11:12' + to_hours(i::INT), '%Y-%m-%dT%H:%M:%SZ') closed_at,
        NULL::VARCHAR merged_at, (80000 + i // 30)::DOUBLE repo_id,
        'https://api.github.com/repos/RealPerson' || i // 30 % 7 || '/secret-repo' || i // 30 repo_url
        FROM range(6000) t(i)""")
    queries = {
        "all_pull_request": "FROM p", "pull_request": "FROM p WHERE id % 2 = 0",
        "repository": """SELECT DISTINCT repo_id::BIGINT id, repo_url url, 'MIT' license, split_part(repo_url, 'repos/', 2)
            full_name, false is_forked, 'Go' "language", 1 forks, 12345 stars FROM p""",
        "all_user": """SELECT DISTINCT user_id::DOUBLE id, "user" login, '2019-03-04T05:06:07Z' created_at FROM p"""}
    result = {}
    for table, query in queries.items():
        result[table] = str(tmp_path / f"{table}.parquet")
        con.execute(f"COPY ({query}) TO '{result[table]}' (FORMAT parquet)")
    return result


def test_the_sample_holds_no_real_name_or_number(files, tmp_path):
    make(files, tmp_path / "sample")
    everything = ""
    con = duckdb.connect()
    for table in files:
        rows = duckdb.sql(f"FROM '{tmp_path}/sample/{table}.parquet'").fetchall()
        assert rows
        everything += str(rows).lower()
        assert con.execute(f"SELECT max(id) FROM '{tmp_path}/sample/{table}.parquet'").fetchone()[0] <= 4500
    # A hash holds only the letters a to f, so none of these words can appear in it by chance.
    numbers = con.execute(f"""SELECT max("number"), max(user_id), max(repo_id)
        FROM '{tmp_path}/sample/all_pull_request.parquet'""").fetchone()
    assert numbers == (30, 7, 150)
    assert con.execute(f"SELECT count(stars) FROM '{tmp_path}/sample/repository.parquet'").fetchone() == (0,)
    for real in ("realperson", "secret-repo", "helper", "05:06:07"):
        assert real not in everything, real
    assert "devin-ai-integration[bot]" in everything
    logins = con.execute(f"SELECT login FROM '{tmp_path}/sample/all_user.parquet' WHERE login LIKE 'x%[bot]'").fetchall()
    assert len(logins) == 1  # another bot is still a bot, without its name


def test_the_links_and_the_order_stay(files, tmp_path):
    make(files, tmp_path / "sample")
    con = duckdb.connect()
    for table in files:
        con.execute(f"CREATE VIEW {table} AS FROM '{tmp_path}/sample/{table}.parquet'")
    assert con.execute("SELECT count(*), count(DISTINCT repo_id), count(DISTINCT id) FROM all_pull_request").fetchone() == (
        4500, 150, 4500)
    assert con.execute("SELECT count(*) FROM pull_request ANTI JOIN all_pull_request USING (id, repo_id, created_at)"
                       ).fetchone() == (0,)
    assert con.execute("SELECT count(*) FROM all_pull_request p ANTI JOIN repository r ON r.id = p.repo_id AND r.url = p.repo_url"
                       ).fetchone() == (0,)
    # Person 1 owns repository 1 in the input. The hashed owner must still equal the hashed person.
    assert con.execute("""SELECT count(DISTINCT u.login) FROM all_user u JOIN repository r
        ON split_part(r.full_name, '/', 1) = u.login""").fetchone() == (5,)
    # The distance between two PRs of one repository does not change.
    assert con.execute("""SELECT DISTINCT max(created_at::TIMESTAMPTZ) - min(created_at::TIMESTAMPTZ) = INTERVAL 29 HOUR
        FROM all_pull_request GROUP BY repo_id""").fetchall() == [(True,)]
    # Times only move later, so no unfinished label window looks finished.
    assert con.execute("SELECT min(created_at) >= '2025-09-01' FROM all_pull_request").fetchone() == (True,)
    hours = con.execute("SELECT DISTINCT substr(created_at, 15) FROM all_pull_request").fetchall()
    assert hours == [("11:12Z",)]
