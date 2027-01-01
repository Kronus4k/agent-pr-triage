"""Load the needed AIDev tables into Snowflake. Dates stay text, nothing is changed."""
import pathlib
import sys
import tempfile

import duckdb

from pr_triage.dataset import connect as connect_files
from pr_triage.settings import RELEASE, REVISION
from pr_triage.warehouse import check_guard, connect

PR_COLUMNS = {
    "id": "NUMBER(38,0)", "number": "NUMBER(38,0)", "agent": "VARCHAR", "user_id": "NUMBER(38,0)", "user": "VARCHAR",
    "state": "VARCHAR", "created_at": "VARCHAR", "closed_at": "VARCHAR", "merged_at": "VARCHAR",
    "repo_id": "NUMBER(38,0)", "repo_url": "VARCHAR",
}
SOURCE = f"{RELEASE}@{REVISION}"
TABLES: dict[str, dict[str, str]] = {
    "pull_request": PR_COLUMNS,
    "all_pull_request": PR_COLUMNS,
    "repository": {
        "id": "NUMBER(38,0)", "url": "VARCHAR", "license": "VARCHAR", "full_name": "VARCHAR", "is_forked": "BOOLEAN",
        "language": "VARCHAR", "forks": "NUMBER(38,0)", "stars": "NUMBER(38,0)",
    },
    "all_user": {"id": "NUMBER(38,0)", "login": "VARCHAR", "created_at": "VARCHAR"},
}


def export(con: duckdb.DuckDBPyConnection, table: str, folder: pathlib.Path) -> int:
    """Write the needed columns to small Parquet files and return the number of rows."""
    target = folder / table
    target.mkdir(parents=True)
    # Some ids are stored as decimals in the source, because a few rows have none.
    columns = ", ".join(f'"{name}"::BIGINT AS "{name}"' if kind.startswith("NUMBER") else f'"{name}"'
                        for name, kind in TABLES[table].items())
    con.execute(f"""COPY (SELECT {columns} FROM {table}_file) TO '{target}'
        (FORMAT parquet, COMPRESSION zstd, PER_THREAD_OUTPUT true, FILE_SIZE_BYTES '100MB')""")
    return con.execute(f"SELECT count(*) FROM '{target}/*.parquet'").fetchone()[0]


def load_statements(table: str, folder: pathlib.Path, fields: dict[str, str] | None = None,
                    source: str = SOURCE) -> list[str]:
    name, new, fields = table.upper(), f"{table.upper()}__NEW", fields or TABLES[table]
    columns = ", ".join(f'"{column.upper()}" {kind}' for column, kind in fields.items())
    values = ", ".join(f'$1:"{column}"::{kind}' for column, kind in fields.items())
    return [
        f"CREATE OR REPLACE TEMPORARY STAGE LOAD_{name} FILE_FORMAT = (TYPE = PARQUET USE_LOGICAL_TYPE = TRUE)",
        f"PUT 'file://{folder / table}/*.parquet' @LOAD_{name} AUTO_COMPRESS = FALSE OVERWRITE = TRUE",
        f"CREATE OR REPLACE TABLE {new} ({columns}, \"SOURCE_REVISION\" VARCHAR, \"LOADED_AT\" TIMESTAMP_NTZ)",
        (f"COPY INTO {new} FROM (SELECT {values}, '{source}', SYSDATE() FROM @LOAD_{name})"
        " ON_ERROR = ABORT_STATEMENT"),
    ]


def is_loaded(cursor, table: str, expected: int) -> bool:
    """True when the live table has all rows of this source already. Then a new load would only cost credits."""
    if not cursor.execute(f"SHOW TABLES LIKE '{table}' IN SCHEMA RAW").fetchall():
        return False
    columns = {row[0] for row in cursor.execute(f"DESCRIBE TABLE RAW.{table.upper()}").fetchall()}
    if columns != {column.upper() for column in TABLES[table]} | {"SOURCE_REVISION", "LOADED_AT"}:
        return False
    return tuple(cursor.execute(f"SELECT COUNT(*), MIN(SOURCE_REVISION), MAX(SOURCE_REVISION) FROM RAW.{table.upper()}")
                 .fetchone()) == (expected, SOURCE, SOURCE)


def load(cursor, table: str, folder: pathlib.Path, expected: int, **options) -> None:
    name = table.upper()
    try:
        for statement in load_statements(table, folder, **options):
            cursor.execute(statement)
        rows = cursor.execute(f"SELECT COUNT(*) FROM {name}__NEW").fetchone()[0]
        if rows != expected:
            raise SystemExit(f"Stop: {name} has {rows} rows in Snowflake and {expected} in the file. "
                             "The old table stays.")
        # One statement replaces the live table, so readers never see an empty one.
        cursor.execute(f"CREATE OR REPLACE TABLE {name} CLONE {name}__NEW")
        print(f"{name}: {rows:,} rows, same as the file")
    finally:
        cursor.execute(f"DROP TABLE IF EXISTS {name}__NEW")


def main() -> None:
    con = connect()
    check_guard(con)
    if "--check" in sys.argv:
        return
    cursor = con.cursor()
    cursor.execute("CREATE SCHEMA IF NOT EXISTS RAW COMMENT = 'AIDev v5 by Hao Li and others, CC BY 4.0'")
    cursor.execute("USE SCHEMA RAW")
    files = connect_files(*TABLES)
    with tempfile.TemporaryDirectory() as temp:
        for table in TABLES:
            expected = export(files, table, pathlib.Path(temp))
            if is_loaded(cursor, table, expected):
                print(f"{table.upper()}: {expected:,} rows are there already")
                continue
            load(cursor, table, pathlib.Path(temp), expected)


if __name__ == "__main__":
    main()
