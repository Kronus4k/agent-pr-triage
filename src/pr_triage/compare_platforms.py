"""Compare the features of Snowflake with those of DuckDB, value by value. The log shows counts only."""
import os

import duckdb

from pr_triage.settings import ROOT
from pr_triage.warehouse import check_guard, connect

RAW = ["pull_request", "all_pull_request", "repository", "all_user", "opening_text"]
TABLES = ["pr_features", "pr_text_features"]
WHOLE = ("INT", "DECIMAL")
TOLERANCE = 2e-6  # averages can differ in the last digits. One second in days is 1.2e-5


def differences(con: duckdb.DuckDBPyConnection, here: str, there: str) -> dict[str, int]:
    """Count the PRs with another value, for each column. Also count the PRs that only one side has."""
    types = {name: kind for name, kind, *_ in con.execute(f"DESCRIBE {here}").fetchall()}
    other = {name.lower() for name, *_ in con.execute(f"DESCRIBE {there}").fetchall()}
    if set(types) != other:
        raise SystemExit(f"Stop: the columns differ: {sorted(set(types) ^ other)}")
    parts = ["count(*) FILTER (a.pr_id IS NULL OR b.pr_id IS NULL)"]
    for name, kind in types.items():
        if any(word in kind for word in WHOLE):
            rule = f"a.{name}::DECIMAL(38, 6) IS DISTINCT FROM b.{name}::DECIMAL(38, 6)"
        elif kind in ("DOUBLE", "FLOAT"):
            far = f"abs(a.{name} - b.{name}::DOUBLE) > {TOLERANCE}"
            rule = f"(a.{name} IS NULL) <> (b.{name} IS NULL) OR coalesce({far}, false)"
        else:
            rule = f"a.{name} IS DISTINCT FROM b.{name}"
        parts.append(f"count(*) FILTER (a.pr_id IS NOT NULL AND b.pr_id IS NOT NULL AND ({rule}))")
    values = con.execute(f"SELECT {', '.join(parts)} FROM {here} a FULL JOIN {there} b ON a.pr_id = b.pr_id").fetchone()
    return dict(zip(["rows on one side only", *types], values, strict=True))


def compare(ours, theirs) -> dict[str, int]:
    """Use a new connection for each table. An unread result would block the next one."""
    with duckdb.connect() as con:
        con.execute("SET TimeZone='UTC'")
        con.register("here", ours)
        con.register("there", theirs)
        return differences(con, "here", "there")


def main() -> None:
    snow = connect()
    check_guard(snow)
    cursor = snow.cursor()
    local = duckdb.connect(os.environ.get("PR_TRIAGE_DUCKDB", str(ROOT / "data" / "pr_triage.duckdb")), read_only=True)
    wrong = 0
    print("\n| table | rows in DuckDB | rows in Snowflake | columns | values that differ |\n| --- | --- | --- | --- | --- |")
    for schema, name in [("raw", t) for t in RAW] + [("features", t) for t in TABLES]:
        rows = local.execute(f"SELECT count(*) FROM {schema}.{name}").fetchall()[0][0]  # fetchone would block the next read
        there = cursor.execute(f"SELECT COUNT(*) FROM {schema}.{name}").fetchone()[0]
        found: dict[str, int] = {}
        if schema == "features":
            ours = local.sql(f"SELECT * FROM {schema}.{name}").to_arrow_table()
            found = compare(ours, cursor.execute(f"SELECT * FROM {schema}.{name}").fetch_arrow_all())
        wrong += sum(found.values()) + (rows != there)
        print(f"| {schema}.{name} | {rows:,} | {there:,} | {len(found) - 1 if found else 'count only'} "
              f"| { {k: v for k, v in found.items() if v} or 'none' } |")
    if wrong:
        raise SystemExit("Stop: Snowflake and DuckDB do not agree.")


if __name__ == "__main__":
    main()
