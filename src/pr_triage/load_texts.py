"""Save the opening texts in Snowflake. Until now they were only in the workflow cache. The log shows counts only."""
import pathlib
import tempfile

import duckdb

from pr_triage.load_raw import load
from pr_triage.opening_text import FOLDER
from pr_triage.warehouse import check_guard, connect

FIELDS = {"pr_id": "NUMBER(38,0)", "status": "VARCHAR", "title": "VARCHAR", "body": "VARCHAR", "is_draft": "BOOLEAN"}


def export(source: pathlib.Path, target: pathlib.Path) -> int:
    """Write one file with all texts. A PR that is there twice would break the features, so stop."""
    target.mkdir(parents=True)
    with duckdb.connect() as con:
        con.execute(f"CREATE TABLE t AS SELECT {', '.join(FIELDS)} FROM '{source}/part-*.parquet'")
        rows, different = con.execute("SELECT count(*), count(DISTINCT pr_id) FROM t").fetchone()
        if rows != different or not rows:
            raise SystemExit(f"Stop: {rows:,} rows for {different:,} PRs.")
        con.execute(f"COPY t TO '{target}/texts.parquet' (FORMAT parquet, COMPRESSION zstd)")
    return rows


def check_not_fewer(cursor, rows: int) -> None:
    """A new collection that is not complete yet must not replace the full copy."""
    if cursor.execute("SHOW TABLES LIKE 'opening_text' IN SCHEMA RAW").fetchall():
        there = cursor.execute("SELECT COUNT(*) FROM RAW.OPENING_TEXT").fetchone()[0]
        if there > rows:
            raise SystemExit(f"Stop: Snowflake has {there:,} texts and the cache has only {rows:,}.")


def main() -> None:
    con = connect()
    check_guard(con)
    cursor = con.cursor()
    cursor.execute("USE SCHEMA RAW")
    with tempfile.TemporaryDirectory() as temp:
        rows = export(FOLDER, pathlib.Path(temp) / "opening_text")
        check_not_fewer(cursor, rows)
        load(cursor, "opening_text", pathlib.Path(temp), rows, fields=FIELDS, source="GitHub API, opening state")


if __name__ == "__main__":
    main()
