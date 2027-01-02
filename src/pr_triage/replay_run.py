"""Measure the locked model on the PRs of a replay. The plan is in docs/specs/4b-replay-test.md.

python -m pr_triage.replay_run prepare 1   add the PRs of replay 1 to the raw tables
python -m pr_triage.replay_run measure 1   score them and compare the flags with what happened
"""
import json
import os
import pathlib
import sys

import duckdb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from pr_triage import embed
from pr_triage.replay_collect import REPLAYS
from pr_triage.replay_model import GOAL, Locked, opening_facts, read_locked
from pr_triage.settings import ROOT
from pr_triage.train import LABEL, SEED, best_limit, load, table, write

RAW = 'id, "number", agent, user_id, "user", state, created_at, closed_at, merged_at, repo_id, repo_url'
MODEL, RULE = "Locked model", "Simple rule"
DRAWS = 2000


def database() -> str:
    return os.environ.get("PR_TRIAGE_DUCKDB", str(ROOT / "data" / "pr_triage.duckdb"))


def folder(replay: str) -> pathlib.Path:
    return ROOT / "data" / "replay" / replay


def check_sources(con: duckdb.DuckDBPyConnection) -> None:
    """February and March 2026 are in both sources. The dataset has another kind of id, so compare by repository and number."""
    con.execute("""CREATE TEMP TABLE both_sources AS SELECT o.agent old_agent, n.agent new_agent,
            o.created_at::TIMESTAMPTZ = n.created_at::TIMESTAMPTZ same_time, n.account_created_at IS NOT NULL person,
            o.user_id IS NOT DISTINCT FROM n.user_id same_user, lower(o."user") = lower(n."user") same_name
        FROM raw.all_pull_request o JOIN new n ON o.repo_id = n.repo_id AND o."number" = n."number" """)
    for row in con.execute("SELECT old_agent, new_agent, count(*) FROM both_sources GROUP BY ALL ORDER BY 3 DESC").fetchall():
        print("BOTH dataset", row[0], "| API", row[1], "|", row[2])
    for row in con.execute("""SELECT person, count(*), avg(same_time::INT), avg(same_user::INT),
            avg(same_name::INT) FROM both_sources GROUP BY 1 ORDER BY 1""").fetchall():
        print("persons" if row[0] else "bots", row[1], "| same time, author id, author name:", [round(v, 4) for v in row[2:]])
        # The features use no id of a bot.
        if row[2] < 0.95 or (row[0] and min(row[3:]) < 0.95):
            raise SystemExit("Stop: authors or opening times differ in more than 5% of the PRs.")
    only = con.execute("""SELECT count(*) FROM raw.all_pull_request o WHERE o.created_at >= '2026-02-01'
        AND o.repo_id IN (SELECT repo_id FROM new) AND (o.repo_id, o."number") NOT IN (SELECT (repo_id, "number") FROM new)
        """).fetchall()[0][0]
    print("PRs from February on that only the dataset has:", only)


def check_once(con: duckdb.DuckDBPyConnection) -> None:
    for name in ("all_pull_request", "pull_request"):
        twice = con.execute(f"""SELECT count(*) FROM (SELECT 1 FROM raw.{name} WHERE repo_id IN (SELECT repo_id FROM new)
            GROUP BY repo_id, "number" HAVING count(*) > 1)""").fetchall()[0][0]
        if twice:
            raise SystemExit(f"Stop: {twice:,} PRs are twice in {name}.")


def prepare(con: duckdb.DuckDBPyConnection, source: pathlib.Path, dates: tuple[str, str]) -> None:
    """The new answers from GitHub replace old rows of the same PR. Endings after the opening do no harm:
    the features count only what happened before each opening."""
    # The ids of GitHub PRs and of the dataset overlap by chance. Negative ids keep the two apart.
    con.execute(f"CREATE TEMP TABLE new AS SELECT * REPLACE (-id AS id) FROM read_parquet('{source}/prs.parquet')")
    con.execute(f"CREATE TEMP TABLE ended AS FROM read_parquet('{source}/endings.parquet')")
    check_sources(con)
    for name in ("all_pull_request", "pull_request"):
        con.execute(f"""UPDATE raw.{name} t SET closed_at = e.closed_at, merged_at = e.merged_at FROM ended e
            WHERE t.id = e.id""")
        con.execute(f"""DELETE FROM raw.{name} t USING new n WHERE t.repo_id = n.repo_id AND t."number" = n."number" """)
        con.execute(f"INSERT INTO raw.{name} BY NAME SELECT {RAW} FROM new")
    check_once(con)
    con.execute("""INSERT INTO raw.all_user BY NAME SELECT DISTINCT user_id id, "user" login, account_created_at created_at
        FROM new WHERE account_created_at IS NOT NULL AND user_id NOT IN (SELECT id FROM raw.all_user WHERE id IS NOT NULL)""")
    con.execute("DELETE FROM raw.opening_text")
    con.execute(f"""INSERT INTO raw.opening_text BY NAME SELECT id pr_id,
            CASE WHEN first_title IS NULL THEN 'unknown' ELSE 'found' END status, first_title title, first_body body,
            first_draft is_draft
        FROM new WHERE created_at >= '{dates[0]}' AND created_at < '{dates[1]}'""")
    print("PRs in the replay period:", con.execute("SELECT count(*) FROM raw.opening_text").fetchone()[0])


def read(con: duckdb.DuckDBPyConnection, source: pathlib.Path) -> pd.DataFrame:
    """One row for each PR of the replay with a known opening state. Every label must be known."""
    agents = con.execute(f"""SELECT -id pr_id, agent_at_opening, user_id IS NOT NULL AND account_created_at IS NOT NULL by_person
        FROM read_parquet('{source}/prs.parquet')""").df()
    frame = load().merge(opening_facts(con), on="pr_id", validate="1:1").merge(agents, on="pr_id", validate="1:1")
    expected = con.execute("SELECT count(*) FROM raw.opening_text WHERE status = 'found'").fetchone()[0]
    if len(frame) != expected or frame[LABEL].isna().any():
        raise SystemExit(f"Stop: {len(frame):,} of {expected:,} PRs have features and a label.")
    # The agent as a tool would see it at opening. The features of the agent follow the dataset, which reads the last text.
    frame["at_opening"] = frame["agent_at_opening"] == frame["agent"]
    return frame.sort_values("pr_id", ignore_index=True)


def flags(label: np.ndarray, score: np.ndarray, limit: float) -> dict:
    flagged = score >= limit
    right = int((flagged & (label == 1)).sum())
    return {"PRs": len(label), "not merged": float(label.mean()), "flagged": float(flagged.mean()),
            "precision": right / int(flagged.sum()) if flagged.any() else None,
            "recall": right / int(label.sum()) if label.any() else None,
            "recall at 60% precision": best_limit(label, score, GOAL)[1] if label.any() else None,
            "average precision": float(average_precision_score(label, score)) if label.any() else None}


def draw(label: np.ndarray, groups: np.ndarray, scores: dict, limits: dict, draws: int) -> dict[str, dict[str, np.ndarray]]:
    """Draw repositories many times. Both models see the same draws."""
    rng = np.random.default_rng(SEED)
    _, codes = np.unique(groups, return_inverse=True)
    rows_of = np.split(np.argsort(codes, kind="stable"), np.cumsum(np.bincount(codes))[:-1])
    names = ("precision", "recall", "recall at 60% precision")
    samples: dict = {model: {name: [] for name in names} for model in scores}
    for _ in range(draws):
        rows = np.concatenate([rows_of[i] for i in rng.integers(0, len(rows_of), len(rows_of))])
        for model, score in scores.items():
            result = flags(label[rows], score[rows], limits[model])
            for name in names:
                samples[model][name].append(np.nan if result[name] is None else result[name])
    return {model: {name: np.array(values) for name, values in parts.items()} for model, parts in samples.items()}


def interval(values: np.ndarray) -> tuple[float, float]:
    if np.isnan(values).all():
        return float("nan"), float("nan")
    low, high = np.nanpercentile(values, [2.5, 97.5])
    return float(low), float(high)


def text_of(ends: tuple[float, float]) -> str:
    return "none" if np.isnan(ends[0]) else f"{ends[0]:.1%} to {ends[1]:.1%}"


def verdict(precision: float | None, real_low: float, main_low: float) -> str:
    """The rule for success. It was fixed before the replay. The last two are the lower ends of the 95% ranges."""
    if precision is None or precision < GOAL:
        return "not reached"
    wins = (real_low > 0) + (main_low > 0)
    return ["not reached", "partly reached", "reached"][wins]


def report(frame: pd.DataFrame, model: Locked, replay: str, draws: int = DRAWS) -> list[str]:
    scores_all = {MODEL: model.score(frame), RULE: model.rule(frame)}
    rule_limit = model.saved["rule_limit"]
    limits = {MODEL: model.saved["limit"], RULE: np.inf if rule_limit is None else rule_limit}
    main = frame["at_opening"].to_numpy()
    label = frame.loc[main, LABEL].to_numpy(int)
    scores = {name: score[main] for name, score in scores_all.items()}
    repo = frame.loc[main, "repo_id"]
    counts = repo.value_counts()
    results = {name: flags(label, score, limits[name]) for name, score in scores.items()}
    samples = draw(label, repo.to_numpy(), scores, limits, draws)
    main_name = "recall at 60% precision"
    difference = results[MODEL][main_name] - results[RULE][main_name]
    ends = interval(samples[MODEL][main_name] - samples[RULE][main_name])
    # A simple rule that misses 60% precision does not count as it is. Then its best limit for these PRs is used.
    other = "recall" if (results[RULE]["precision"] or 0) >= GOAL else main_name
    real = results[MODEL]["recall"] - results[RULE][other]
    real_ends = interval(samples[MODEL]["recall"] - samples[RULE][other])
    parts = [f"# Replay test {replay}", (
        f"{len(label):,} PRs in {len(counts):,} repositories, opened from {frame['opened_at'].min():%Y-%m-%d} to "
        f"{frame['opened_at'].max():%Y-%m-%d}. The largest repository has {counts.iloc[0] / len(label):.1%} of the PRs, "
        f"the 10 largest have {counts.iloc[:10].sum() / len(label):.1%}. {(~main).sum():,} more PRs got their agent line "
        "after opening and count only in the last table.")]
    parts.append("## Result\n\n" + table({"Flag always": flags(label, np.ones(len(label)), 0.5)} | results))
    lines = ["| | " + " | ".join(samples[MODEL]) + " |", "|" + " --- |" * (len(samples[MODEL]) + 1)]
    lines += [f"| {name} | " + " | ".join(text_of(interval(v)) for v in samples[name].values()) + " |" for name in scores]
    parts.append("## 95% ranges\n\n" + "\n".join(lines))
    parts.append("## The rule for success\n\n" + "\n".join([
        f"1. Precision of the flag: {results[MODEL]['precision'] or 0:.1%}. The goal is at least 60%.",
        (f"2. Recall of the flag against the simple rule ({other}): {100 * real:+.1f} points, "
         f"range {100 * real_ends[0]:+.1f} to {100 * real_ends[1]:+.1f}."),
        (f"3. Recall at 60% precision against the simple rule: {100 * difference:+.1f} points, "
         f"range {100 * ends[0]:+.1f} to {100 * ends[1]:+.1f}."),
        f"\nVerdict: {verdict(results[MODEL]['precision'], real_ends[0], ends[0])}"]))
    parts.append("## Recall at other precision levels\n\n" + table(
        {name: {f"{level:.0%}": best_limit(label, score, level)[1] for level in (0.5, 0.6, 0.7, 0.8, 0.9)}
         for name, score in scores.items()}))
    part = frame[main]
    groups = {f"agent {a}": part["agent"] == a for a in sorted(part["agent"].unique())}
    groups |= {f"opened in {m}": part["opened_at"].dt.strftime("%Y-%m") == m
               for m in sorted(part["opened_at"].dt.strftime("%Y-%m").unique())}
    groups |= {"opened by a person": part["by_person"], "opened by a bot account": ~part["by_person"],
               "without the 10 largest repositories": ~part["repo_id"].isin(counts.index[:10])}
    for name, score in scores.items():
        parts.append(f"## Groups: {name}\n\n" + table(
            {g: flags(label[mask.to_numpy()], score[mask.to_numpy()], limits[name]) for g, mask in groups.items() if mask.any()}))
    everyone = frame[LABEL].to_numpy(int)
    parts.append("## All PRs by the rule of the dataset, also with a later agent line\n\n" + table(
        {name: flags(everyone, score, limits[name]) for name, score in scores_all.items()}))
    return parts


def measure(con: duckdb.DuckDBPyConnection, replay: str) -> None:
    source, model = folder(replay), read_locked()
    frame = read(con, source)
    unknown = con.execute(f"""SELECT count(*), avg(f.{LABEL}) FROM raw.opening_text o JOIN features.pr_features f USING (pr_id)
        WHERE o.status <> 'found'""").fetchone()
    left_out = f"{unknown[0]:,} PRs are left out, because their opening state is not known."
    if unknown[0]:
        left_out += f" {unknown[1]:.1%} of them were not merged."
    write(f"replay_{replay}.md", [*report(frame, model, replay), left_out])
    scored = frame[["pr_id", "repo_id", "opened_at", "agent", "at_opening", LABEL]].assign(
        pr_id=-frame["pr_id"], score=model.score(frame), rule_score=model.rule(frame), flagged=lambda d: d["score"] >= model.saved["limit"])
    with duckdb.connect() as out:
        out.register("scored", scored)
        out.execute(f"COPY (FROM scored) TO '{source}/scores.parquet' (FORMAT parquet)")


def main() -> None:
    step, replay = sys.argv[1], sys.argv[2]
    if step == "prepare":
        with duckdb.connect(database()) as con:
            prepare(con, folder(replay), REPLAYS[replay])
        return
    embed.main()
    with duckdb.connect(database(), read_only=True) as con:
        print("model:", json.dumps({k: v for k, v in read_locked().saved.items()
                                    if k in ("kind", "author_facts", "arguments", "limit", "rule_limit", "learned_from")}))
        measure(con, replay)


if __name__ == "__main__":
    main()
