"""Create the raw tables in a local DuckDB file, from the full dataset or from a folder with Parquet files."""
import argparse
import os
import pathlib

import duckdb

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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", action="store_true", help="use the small sample in the repository")
    sample = parser.parse_args().sample
    if sample:
        files = {table: str(ROOT / "sample" / f"{table}.parquet") for table in RAW}
    else:
        from pr_triage.dataset import download

        files = {table: download(table) for table in RAW}
    build(pathlib.Path(os.environ.get("PR_TRIAGE_DUCKDB", ROOT / "data" / "pr_triage.duckdb")), files)


if __name__ == "__main__":
    main()
