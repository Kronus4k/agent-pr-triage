"""Save the PRs, the scores and the real endings of a replay in Snowflake, then export the final tables to Parquet.

python -m pr_triage.store_replay load 1    needs the files of the replay in data/replay/1
python -m pr_triage.store_replay export 1  writes the tables without names and texts to out/export
"""
import pathlib
import shutil
import sys
import tempfile

import duckdb

from pr_triage.load_raw import load
from pr_triage.replay_collect import COLUMNS
from pr_triage.settings import ROOT
from pr_triage.warehouse import check_guard, connect

KINDS = {"BIGINT": "NUMBER(38,0)", "VARCHAR": "VARCHAR", "BOOLEAN": "BOOLEAN"}
PRS = {name: KINDS[kind] for name, kind in COLUMNS.items()}
SCORES = {"pr_id": "NUMBER(38,0)", "repo_id": "NUMBER(38,0)", "opened_at": "TIMESTAMP_NTZ", "agent": "VARCHAR",
          "at_opening": "BOOLEAN", "is_not_merged": "NUMBER(38,0)", "score": "DOUBLE", "rule_score": "DOUBLE",
          "flagged": "BOOLEAN"}
# These tables hold no name, no title and no text. The others stay in Snowflake and in the workflow cache.
EXPORT = ["FEATURES.PR_FEATURES", "FEATURES.PR_TEXT_FEATURES", "INTERMEDIATE.INT_LABELS", "RAW.REPLAY_{replay}_SCORES"]
PRIVATE = {"USER", "AUTHOR_LOGIN", "TITLE", "BODY", "FIRST_TITLE", "FIRST_BODY", "REPO_URL"}


def rows_in(file: pathlib.Path) -> int:
    with duckdb.connect() as con:
        return con.execute(f"SELECT count(*) FROM read_parquet('{file}')").fetchall()[0][0]


def load_replay(cursor, source: pathlib.Path, replay: str) -> None:
    cursor.execute("USE SCHEMA RAW")
    with tempfile.TemporaryDirectory() as temp:
        for file, fields in (("prs", PRS), ("scores", SCORES)):
            table = f"replay_{replay}_{file}"
            (pathlib.Path(temp) / table).mkdir()
            shutil.copy(source / f"{file}.parquet", pathlib.Path(temp) / table)
            load(cursor, table, pathlib.Path(temp), rows_in(source / f"{file}.parquet"), fields=fields,
                 source=f"GitHub API, replay {replay}")


def export(cursor, target: pathlib.Path, replay: str) -> None:
    """Write each table to one file. The number of rows must be the same and no private column may be there."""
    target.mkdir(parents=True, exist_ok=True)
    for name in (table.format(replay=replay) for table in EXPORT):
        data = cursor.execute(f"SELECT * FROM {name}").fetch_arrow_all()
        if found := PRIVATE & {column.upper() for column in data.column_names}:
            raise SystemExit(f"Stop: {name} has private columns: {sorted(found)}")
        file = target / f"{name.lower().replace('.', '_')}.parquet"
        with duckdb.connect() as con:
            con.register("data", data)
            con.execute(f"COPY (FROM data) TO '{file}' (FORMAT parquet, COMPRESSION zstd)")
        there = cursor.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        if rows_in(file) != there:
            raise SystemExit(f"Stop: {name} has {there:,} rows, the file has {rows_in(file):,}.")
        print(f"{name}: {there:,} rows, {len(data.column_names)} columns, {file.stat().st_size / 1e6:.1f} MB")


def main() -> None:
    con = connect()
    check_guard(con)
    replay = sys.argv[2]
    if sys.argv[1] == "load":
        load_replay(con.cursor(), ROOT / "data" / "replay" / replay, replay)
    else:
        export(con.cursor(), pathlib.Path("out/export"), replay)


if __name__ == "__main__":
    main()
