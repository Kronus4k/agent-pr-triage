"""Make the small sample for visitors. The rules are in docs/specs/2b-visitor-sample.md."""
import base64
import pathlib
import secrets
import sys

import duckdb

from pr_triage.build_local import RAW

REPOSITORIES = 150
SMALLEST, LARGEST = 20, 150
# The own accounts of the agents. Every other bot gets a hash that still ends with [bot].
AGENT_BOTS = ("copilot", "claude", "claude[bot]", "cursor[bot]", "devin-ai-integration[bot]", "google-labs-jules[bot]")


def make(files: dict[str, str], folder: pathlib.Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(16)
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    for table, columns in RAW.items():
        con.execute(f"CREATE VIEW {table}_file AS SELECT {columns} FROM read_parquet('{files[table]}')")
    con.execute(f"CREATE MACRO hide(name) AS 'x' || substr(sha256('{key}' || lower(name)), 1, 12)")
    con.execute(f"""CREATE MACRO hide_login(login) AS CASE WHEN lower(login) IN {AGENT_BOTS} THEN login
        WHEN lower(login) LIKE '%[bot]' THEN hide(login) || '[bot]' ELSE hide(login) END""")
    con.execute(f"""CREATE TABLE repos AS SELECT repo_id, any_value(repo_url) repo_url,
            row_number() OVER (ORDER BY sha256('{key}' || repo_id)) new_id,
            (hash('{key}' || repo_id) % 5)::INT AS weeks
        FROM (SELECT repo_id, repo_url FROM all_pull_request_file JOIN repository_file r ON r.id = repo_id
            WHERE repo_id IN (SELECT repo_id FROM pull_request_file))
        GROUP BY repo_id HAVING count(*) BETWEEN {SMALLEST} AND {LARGEST}
        ORDER BY new_id LIMIT {REPOSITORIES}""")
    con.execute(f"""CREATE TABLE prs AS SELECT p.*, r.new_id new_repo, r.weeks,
            row_number() OVER (ORDER BY sha256('{key}' || p.id)) new_id,
            row_number() OVER (PARTITION BY repo_id ORDER BY "number") new_number,
            'https://api.github.com/repos/' || hide(split_part(split_part(p.repo_url, '/repos/', 2), '/', 1)) || '/'
                || hide(split_part(split_part(p.repo_url, '/repos/', 2), '/', 2)) new_url
        FROM all_pull_request_file p JOIN repos r USING (repo_id)""")
    con.execute(f"""CREATE TABLE people AS SELECT user_id, any_value("user") login,
            row_number() OVER (ORDER BY sha256('{key}' || user_id)) new_id
        FROM prs WHERE user_id IS NOT NULL GROUP BY user_id""")

    def moved(column: str) -> str:
        return f"strftime({column}::TIMESTAMPTZ + to_days((weeks * 7)::INT), '%Y-%m-%dT%H:%M:%SZ') {column}"

    pr_columns = f"""SELECT p.new_id id, new_number "number", agent, u.new_id user_id,
            hide_login("user") "user", state,
            {moved('created_at')}, {moved('closed_at')}, {moved('merged_at')}, new_repo repo_id, new_url repo_url
        FROM prs p LEFT JOIN people u USING (user_id)"""
    queries = {
        "all_pull_request": f"{pr_columns} ORDER BY 1",
        "pull_request": f"{pr_columns} WHERE id IN (SELECT id FROM pull_request_file) ORDER BY 1",
        "repository": """SELECT repos.new_id id, any_value(new_url) url, NULL::VARCHAR license,
                any_value(split_part(new_url, '/repos/', 2)) full_name, any_value(r.is_forked) is_forked,
                any_value(r."language") "language", NULL::BIGINT forks, NULL::BIGINT stars
            FROM repository_file r JOIN repos ON r.id = repos.repo_id JOIN prs USING (repo_id)
            GROUP BY repos.new_id ORDER BY 1""",
        # Only the month of the account date. The exact second would lead to the person.
        "all_user": """SELECT new_id id, hide_login(u.login) login,
                strftime(date_trunc('month', f.created_at::TIMESTAMPTZ), '%Y-%m-%dT00:00:00Z') created_at
            FROM people u LEFT JOIN all_user_file f ON f.id = u.user_id ORDER BY 1""",
    }
    for table, query in queries.items():
        con.execute(f"COPY ({query}) TO '{folder / table}.parquet' (FORMAT parquet, COMPRESSION zstd, COMPRESSION_LEVEL 19)")


def main() -> None:
    from pr_triage.dataset import download

    folder = pathlib.Path(sys.argv[1])
    make({table: download(table) for table in RAW}, folder)
    for table in RAW:
        data = (folder / f"{table}.parquet").read_bytes()
        rows = duckdb.sql(f"SELECT count(*) FROM '{folder / table}.parquet'").fetchall()[0][0]
        print(f"{table}: {rows:,} rows, {len(data):,} bytes")
        text = base64.b64encode(data).decode()
        for start in range(0, len(text), 4000):
            print(f"FILE {table} {text[start:start + 4000]}")


if __name__ == "__main__":
    main()
