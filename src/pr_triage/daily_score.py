"""Score the new PRs of each day with the locked model. The plan is in docs/specs/4c-daily-scores.md.

python -m pr_triage.daily_score collect daily  read the PRs from GitHub
python -m pr_triage.daily_score prepare daily  add them to the raw tables. Then dbt builds the features
python -m pr_triage.daily_score score daily    score the PRs that have no score yet
python -m pr_triage.daily_score store daily    save all scores in Snowflake

python -m pr_triage.daily_score check 1        score Replay 1 with this code and compare with its saved scores

"trial" instead of "daily" uses PRs of January 1 and 2. The log shows counts only. It never shows how a PR ended.
"""
import hashlib
import os
import pathlib
import sys
import tempfile
from datetime import UTC, datetime, timedelta

import duckdb
import pandas as pd

from pr_triage.features import CATEGORIES, FEATURES, TEXT_CATEGORIES, TEXT_FEATURES
from pr_triage.replay_collect import gather
from pr_triage.replay_model import LOCKED, Locked, read_locked
from pr_triage.replay_run import database, folder, prepare
from pr_triage.settings import ROOT

# The first opening day and the first day after the last opening day, in UTC.
WINDOWS = {"daily": ("2027-01-03", "2027-02-01"), "trial": ("2027-01-01", "2027-01-03")}
SEARCH_DELAY = timedelta(hours=1)  # the search of GitHub needs time to find a new PR
NEEDS_EARLIER = datetime(2027, 1, 5, tzinfo=UTC)
LAST_RUN = timedelta(days=2)  # a later score would be too far from the opening
SCORES = {"pr_id": "BIGINT", "repo_id": "BIGINT", "pr_number": "BIGINT", "opened_at": "TIMESTAMP", "agent": "VARCHAR",
          "at_opening": "BOOLEAN", "score": "DOUBLE", "rule_score": "DOUBLE", "flagged": "BOOLEAN",
          "rule_flagged": "BOOLEAN", "scored_at": "TIMESTAMP", "model_hash": "VARCHAR"}
KINDS = {"BIGINT": "NUMBER(38,0)", "TIMESTAMP": "TIMESTAMP_NTZ"}


def scores_file(name: str) -> pathlib.Path:
    return ROOT / "data" / "daily" / name / "scores.parquet"


def prs_folder(name: str) -> pathlib.Path:
    """These files hold endings, also of PRs of Replay 2. They stay outside the folder that is saved."""
    return ROOT / "data" / "daily_prs" / name


def read(con: duckdb.DuckDBPyConnection, source: pathlib.Path) -> pd.DataFrame:
    """The PRs of the period with a known opening state. It reads no label."""
    frame = con.execute(f"""SELECT f.pr_id, f.repo_id, f.opened_at, n.agent_at_opening IS NOT DISTINCT FROM f.agent at_opening,
            {', '.join(f'f.{name}' for name in FEATURES)}, {', '.join(f't.{name}' for name in TEXT_FEATURES)}
        FROM features.pr_features f JOIN features.pr_text_features t USING (pr_id)
        JOIN read_parquet('{source}/prs.parquet') n ON n.id = -f.pr_id ORDER BY f.pr_id""").df()
    numbers = [name for name in FEATURES + TEXT_FEATURES if name not in CATEGORIES + TEXT_CATEGORIES]
    frame[numbers] = frame[numbers].astype(float)
    for name in CATEGORIES:
        frame[name] = frame[name].astype(object).where(frame[name].notna(), "unknown")
    return frame


def score(frame: pd.DataFrame, model: Locked, now: datetime) -> pd.DataFrame:
    saved = model.saved
    rule = model.rule(frame)
    return frame[["repo_id", "opened_at", "agent", "at_opening"]].assign(
        pr_id=-frame["pr_id"], pr_number=frame["pr_number"].astype("int64"), score=model.score(frame), rule_score=rule,
        flagged=lambda d: d["score"] >= saved["limit"],
        rule_flagged=rule >= saved["rule_limit"] if saved["rule_limit"] is not None else False,
        scored_at=pd.Timestamp(now).tz_localize(None), model_hash=hashlib.sha256(LOCKED.read_bytes()).hexdigest())


def may_continue(name: str, file: pathlib.Path, now: datetime) -> None:
    """Scoring old PRs again with a new time must be a choice and never an accident."""
    if name != "daily":
        return
    if now >= datetime.fromisoformat(WINDOWS[name][1]).replace(tzinfo=UTC) + LAST_RUN:
        raise SystemExit("Stop: the period is over.")
    if now >= NEEDS_EARLIER and not file.exists() and os.environ.get("NO_EARLIER_SCORES") != "true":
        raise SystemExit("Stop: the scores of the earlier days are missing.")


def add(file: pathlib.Path, new: pd.DataFrame) -> tuple[int, int]:
    """Add the PRs that have no score yet. Return how many are new and how many there are now."""
    columns = ", ".join(f"{column}::{kind} {column}" for column, kind in SCORES.items())
    file.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as con:
        con.register("new", new)
        con.execute("CREATE TABLE scores(" + ", ".join(f"{column} {kind}" for column, kind in SCORES.items()) + ")")
        if file.exists():
            con.execute(f"INSERT INTO scores BY NAME FROM '{file}'")
        before = con.execute("SELECT count(*) FROM scores").fetchone()[0]
        con.execute(f"INSERT INTO scores SELECT {columns} FROM new WHERE pr_id NOT IN (SELECT pr_id FROM scores)")
        rows, different = con.execute("SELECT count(*), count(DISTINCT pr_id) FROM scores").fetchone()
        if rows != different:
            raise SystemExit(f"Stop: {rows:,} scores for {different:,} PRs.")
        con.execute(f"COPY (FROM scores ORDER BY pr_id) TO '{file}.new' (FORMAT parquet, COMPRESSION zstd)")
    pathlib.Path(f"{file}.new").rename(file)
    return rows - before, rows


def show(file: pathlib.Path) -> None:
    for day, prs, flagged, rule in duckdb.sql(f"""SELECT opened_at::DATE, count(*), count(*) FILTER (flagged),
            count(*) FILTER (rule_flagged) FROM '{file}' GROUP BY 1 ORDER BY 1""").fetchall():
        print("DAY", day, "| PRs", prs, "| flagged", flagged, "| flagged by the simple rule", rule)


def compare(new: pd.DataFrame, old: pathlib.Path) -> None:
    both = new.merge(duckdb.sql(f"SELECT pr_id, score, rule_score, flagged, at_opening FROM '{old}'").df(),
                     on="pr_id", how="outer", suffixes=("", "_old"), indicator=True)
    lonely = int((both["_merge"] != "both").sum())
    far = {name: float((both[name].astype(float) - both[f"{name}_old"].astype(float)).abs().max())
           for name in ("score", "rule_score", "flagged", "at_opening")}
    print(f"{len(both):,} PRs, {lonely:,} only on one side. Largest differences: {far}")
    if lonely or max(far.values()) > 1e-9:
        raise SystemExit("Stop: the scores are not the same as in the replay.")


def check_unchanged(cursor, file: pathlib.Path, table: str) -> None:
    """Every score in Snowflake must be in the file with the same values. An old file with new scores would change history."""
    if not cursor.execute(f"SHOW TABLES LIKE '{table}' IN SCHEMA RAW").fetchall():
        return
    columns = "pr_id, score, rule_score, scored_at, model_hash"
    there = set(cursor.execute(f"SELECT {columns} FROM RAW.{table.upper()}").fetchall())
    lost = there - set(duckdb.sql(f"SELECT {columns} FROM '{file}'").fetchall())
    if lost:
        raise SystemExit(f"Stop: {len(lost):,} of {len(there):,} scores in Snowflake are missing or different in the file.")


def store(cursor, file: pathlib.Path, name: str) -> None:
    from pr_triage.load_raw import load

    table = "daily_scores" if name == "daily" else "daily_scores_trial"
    rows = duckdb.sql(f"SELECT count(*) FROM '{file}'").fetchall()[0][0]
    cursor.execute("USE SCHEMA RAW")
    check_unchanged(cursor, file, table)
    with tempfile.TemporaryDirectory() as temp:
        part = pathlib.Path(temp) / table
        part.mkdir()
        (part / file.name).write_bytes(file.read_bytes())
        load(cursor, table, pathlib.Path(temp), rows, fields={c: KINDS.get(kind, kind) for c, kind in SCORES.items()},
             source="GitHub API, daily scores")


def main() -> None:
    step, name = sys.argv[1], sys.argv[2]
    if step == "check":
        source = folder(name)
        with duckdb.connect(database(), read_only=True) as con:
            compare(score(read(con, source), read_locked(), datetime.now(UTC)), source / "scores.parquet")
        return
    start, end = (datetime.fromisoformat(day).replace(tzinfo=UTC) for day in WINDOWS[name])
    now, file, source = datetime.now(UTC).replace(microsecond=0), scores_file(name), prs_folder(name)
    if step == "collect":
        may_continue(name, file, now)
        if now - SEARCH_DELAY <= start:
            raise SystemExit("Stop: the period has not started yet.")
        gather(source, min(now - SEARCH_DELAY, end))
    elif step == "prepare":
        with duckdb.connect(database()) as con:
            prepare(con, source, WINDOWS[name])
    elif step == "score":
        with duckdb.connect(database(), read_only=True) as con:
            frame = read(con, source)
            asked = con.execute("SELECT count(*) FROM raw.opening_text").fetchone()[0]
        new, rows = add(file, score(frame, read_locked(), now))
        print(f"{asked:,} PRs in the period, {asked - len(frame):,} without a known opening state, "
              f"{new:,} new scores, {rows:,} scores now")
        show(file)
    else:
        from pr_triage.warehouse import check_guard, connect

        con = connect()
        check_guard(con)
        store(con.cursor(), file, name)


if __name__ == "__main__":
    main()
