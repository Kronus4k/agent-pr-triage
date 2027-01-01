"""Create the raw tables in a local DuckDB file.

python -m pr_triage.build_local           the full dataset, a download of several gigabytes
python -m pr_triage.build_local --sample  the small sample in this repository
"""
import os
import pathlib
import sys

import duckdb

from pr_triage.dataset import download
from pr_triage.settings import ROOT

PR_COLUMNS = 'id, "number", agent, user_id, "user", state, created_at, closed_at, merged_at, repo_id::BIGINT repo_id, repo_url'
RAW = {
    "pull_request": PR_COLUMNS,
    "all_pull_request": PR_COLUMNS,
    "repository": "id, url, license, full_name, is_forked, language, forks, stars",
    "all_user": "id::BIGINT id, login, created_at",
}


def build(database: pathlib.Path, files: dict[str, str]) -> None:
    database.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(database)) as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        for table, columns in RAW.items():
            con.execute(f"CREATE OR REPLACE TABLE raw.{table} AS SELECT {columns} FROM read_parquet('{files[table]}')")
            print(f"raw.{table}: {con.execute(f'SELECT count(*) FROM raw.{table}').fetchone()[0]:,} rows")


def add_opening_texts(database: pathlib.Path, folder: pathlib.Path = ROOT / "data" / "opening") -> None:
    """The texts come from the GitHub API and not from the dataset. Without them the table is empty."""
    found = any(folder.glob("part-*.parquet"))
    with duckdb.connect(str(database)) as con:
        con.execute("""CREATE OR REPLACE TABLE raw.opening_text(pr_id BIGINT, status VARCHAR, title VARCHAR,
            body VARCHAR, is_draft BOOLEAN)""")
        if found:
            con.execute(f"INSERT INTO raw.opening_text BY NAME FROM '{folder}/part-*.parquet'")
        print(f"raw.opening_text: {con.execute('SELECT count(*) FROM raw.opening_text').fetchone()[0]:,} rows")


def main() -> None:
    database = pathlib.Path(os.environ.get("PR_TRIAGE_DUCKDB", ROOT / "data" / "pr_triage.duckdb"))
    sample = "--sample" in sys.argv
    build(database, {table: str(ROOT / "sample" / f"{table}.parquet") if sample else download(table) for table in RAW})
    add_opening_texts(database)


if __name__ == "__main__":
    main()
