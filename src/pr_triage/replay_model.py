"""Choose and lock the model for the replay test. The plan is in docs/specs/4b-replay-test.md.

python -m pr_triage.replay_model         part 1: choose on October and December 2025.
python -m pr_triage.replay_model --lock  train the chosen model once and print it, so it can be saved in the repository.
"""
import base64
import gzip
import hashlib
import json
import os
import sys

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.metrics import average_precision_score

from pr_triage import embed
from pr_triage.features import CATEGORIES, FEATURES, TEXT_CATEGORIES, TEXT_FEATURES
from pr_triage.replay_repositories import replay_repositories
from pr_triage.settings import LABEL_WINDOW_DAYS, ROOT
from pr_triage.train import LABEL, SEED, Boosted, SimpleRule, best_limit, load, table, write

GOAL = 0.60
MARGIN = 0.01  # a simpler candidate may be this much lower
OCTOBER, DECEMBER = "October 2025", "December 2025"
# Learn before, check from, check until, and the day from which authors have no history in other repositories.
PERIODS = {OCTOBER: ("2025-08-02", "2025-10-01", "2025-11-02", None),
           DECEMBER: ("2025-10-02", "2025-12-01", "2026-01-01", "2025-07-01")}
LEARN_END = "2026-01-31"  # the last PRs whose 60 days fit in the dataset opened the day before
AUTHOR = ["author_opened", "author_still_open", "author_merged_share", "author_opened_30d", "author_merged_share_30d"]
TREES = [(leaves, smallest, rounds) for leaves in (15, 63) for smallest in (50, 400) for rounds in (100, 300, 600)]
SIZES = (16, 48)
CHOICE = ROOT / "models" / "replay_choice.json"
LOCKED = ROOT / "models" / "replay_model.json.gz"
VECTOR = "vector_row"
MIN_ASKED = 0.99


class Model:
    """LightGBM with a chosen group of facts. PCA learns only from the PRs to learn from."""

    vectors: np.ndarray = np.empty((0, 0))

    def __init__(self, kind: str, author: bool, size: int, *trees: int):
        self.kind, self.size = kind, size if kind == "C" else 0
        text = kind != "A"
        self.facts = [f for f in FEATURES if author or f not in AUTHOR] + (TEXT_FEATURES if text else [])
        self.names = [f"meaning_{i}" for i in range(self.size)]
        self.boosted = Boosted(*trees, features=self.facts + self.names,
                               categories=CATEGORIES + (TEXT_CATEGORIES if text else []))

    def add(self, frame: pd.DataFrame) -> pd.DataFrame:
        if not self.size:
            return frame
        numbers = (self.vectors[frame[VECTOR]].astype(np.float32) - self.mean) @ self.components.T
        return pd.concat([frame[self.facts], pd.DataFrame(numbers, frame.index, self.names)], axis=1)

    def fit(self, frame: pd.DataFrame, label: np.ndarray) -> "Model":
        if self.size:
            pca = PCA(self.size, random_state=SEED).fit(self.vectors[frame[VECTOR]].astype(np.float32))
            self.mean, self.components = pca.mean_, pca.components_
        self.boosted.fit(self.add(frame), label)
        return self

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        return self.boosted.score(self.add(frame))


def author_history(con: duckdb.DuckDBPyConnection, start: str, end: str, gap: str | None) -> pd.DataFrame:
    """Count the history of each author again. From the day `gap` on, only the repository of the PR itself counts."""
    seen = f"(h.repo_id IS NOT DISTINCT FROM p.repo_id OR %s < TIMESTAMP '{gap}')" if gap else "(%s IS NOT NULL)"
    ended = f"h.ended_at < p.opened_at AND {seen % 'h.ended_at'}"
    recent = f"{ended} AND h.ended_at + INTERVAL 30 DAY >= p.opened_at"
    return con.execute(f"""SELECT p.pr_id, count(h.pr_id)::DOUBLE author_opened,
            (count(h.pr_id) - count(*) FILTER ({ended}))::DOUBLE author_still_open,
            avg(h.is_merged) FILTER ({ended}) author_merged_share,
            (count(*) FILTER (h.opened_at + INTERVAL 30 DAY >= p.opened_at))::DOUBLE author_opened_30d,
            avg(h.is_merged) FILTER ({recent}) author_merged_share_30d
        FROM staging.stg_pull_requests p LEFT JOIN staging.stg_pull_requests h
            ON h.author_id = p.author_id AND h.opened_at < p.opened_at AND {seen % 'h.opened_at'}
        WHERE p.is_in_scope AND NOT p.author_is_bot AND p.author_id IS NOT NULL
            AND p.opened_at >= TIMESTAMP '{start}' AND p.opened_at < TIMESTAMP '{end}'
        GROUP BY p.pr_id""").df()


def similar_repositories(con: duckdb.DuckDBPyConnection, start: str) -> set[int]:
    """Repositories that pass the main rules of spec 4a when only the time before the check is known."""
    return {row[0] for row in con.execute(f"""SELECT repo_id FROM staging.stg_pull_requests
        WHERE is_in_scope AND opened_at < TIMESTAMP '{start}' GROUP BY repo_id
        HAVING count(*) FILTER (opened_at >= TIMESTAMP '{start}' - INTERVAL 61 DAY) BETWEEN 20 AND 600
            AND count(DISTINCT author_id) >= 3 AND NOT bool_or(author_is_owner)
            AND min(opened_at) <= TIMESTAMP '{start}' - INTERVAL 90 DAY""").fetchall()}


def excluded_repositories(con: duckdb.DuckDBPyConnection) -> set[int]:
    names = replay_repositories()
    found = con.execute("SELECT id, lower(full_name) FROM raw.repository WHERE lower(full_name) IN (SELECT unnest(?))",
                        [names]).fetchall()
    if {name for _, name in found} != set(names):
        raise SystemExit("Stop: some replay repositories are not in the dataset.")
    return {repo for repo, _ in found}


def opening_facts(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Text facts and the row of the embedding, for the PRs with a known opening state."""
    numbers = [name for name in TEXT_FEATURES if name not in TEXT_CATEGORIES]
    facts = con.execute(f"SELECT pr_id, {', '.join(TEXT_FEATURES)} FROM features.pr_text_features").df()
    facts[numbers] = facts[numbers].astype(float)
    ids, Model.vectors = embed.read(embed.FOLDER)
    return facts.merge(pd.DataFrame({"pr_id": ids, VECTOR: np.arange(len(ids))}), on="pr_id", validate="1:1")


def known_opening(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """The PRs to choose and to learn with: a known label and a known opening state."""
    asked = {row[0] for row in con.execute("SELECT pr_id FROM raw.opening_text").fetchall()}
    frame = load()
    frame = frame[frame["opened_at"] < pd.Timestamp(LEARN_END)]
    share = frame["pr_id"].isin(asked).groupby(frame["opened_at"].dt.strftime("%Y-%m")).mean()
    print(f"GitHub was asked for {frame['pr_id'].isin(asked).mean():.1%} of {len(frame):,} PRs, "
          f"at least {share.min():.1%} in each month")
    if share.min() < MIN_ASKED:
        raise SystemExit("Stop: finish the collection first.")
    return frame.merge(opening_facts(con), on="pr_id", validate="1:1").sort_values("pr_id", ignore_index=True)


def make_period(frame: pd.DataFrame, dates: tuple, history: pd.DataFrame, similar: set[int],
                excluded: set[int]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The PRs to learn from and the PRs to check. They share no repository."""
    learn_end, start, end = (pd.Timestamp(d) for d in dates[:3])
    if learn_end + pd.Timedelta(days=LABEL_WINDOW_DAYS) > start:
        raise ValueError("The training labels are not known yet when the check period starts.")
    opened, repo = frame["opened_at"], frame["repo_id"]
    check = frame[(opened >= start) & (opened < end) & repo.isin(similar - excluded)]
    learn = frame[(opened < learn_end) & ~repo.isin(excluded) & ~repo.isin(check["repo_id"])]
    # Bots have no row in the history and keep their empty values.
    check = check.drop(columns=AUTHOR).merge(history, on="pr_id", how="left", validate="1:1")
    return learn, check


def options() -> dict[tuple[str, bool], list[tuple]]:
    """Simple candidates first. Each one is a kind, with or without author facts, and its possible settings."""
    return {(kind, author): [(size, *trees) for size in (SIZES if kind == "C" else (0,)) for trees in TREES]
            for kind in "ABC" for author in (False, True)}


def name_of(kind: str, author: bool) -> str:
    return kind if author else f"{kind} without author facts"


def evaluate(periods: dict[str, tuple[pd.DataFrame, pd.DataFrame]]) -> dict[tuple, dict]:
    """Settings by mean average precision. Keep the scores of the best settings for both periods."""
    best: dict[tuple, dict] = {}
    for (kind, author), settings in options().items():
        for arguments in settings:
            scores, quality = {}, []
            for period, (learn, check) in periods.items():
                model = Model(kind, author, *arguments).fit(learn, learn[LABEL].to_numpy(int))
                scores[period] = model.score(check)
                quality.append(average_precision_score(check[LABEL], scores[period]))
            print(f"{name_of(kind, author)} {arguments}: average precision "
                  + ", ".join(f"{q:.4f}" for q in quality), flush=True)
            if (kind, author) not in best or np.mean(quality) > best[kind, author]["quality"]:
                best[kind, author] = {"quality": float(np.mean(quality)), "arguments": arguments, "scores": scores}
    return best


def add_limits(entry: dict, periods: dict) -> dict:
    found = {period: best_limit(check[LABEL].to_numpy(int), entry["scores"][period], GOAL)
             for period, (_, check) in periods.items()}
    return entry | {"limits": {p: f[0] for p, f in found.items()}, "recall": {p: f[1] for p, f in found.items()},
                    "limit": max(f[0] for f in found.values())}


def decide(results: dict[tuple, dict]) -> tuple[str, bool] | None:
    """Rules 2, 3 and 5 of the plan."""
    ready = {key: r for key, r in results.items() if np.isfinite(r["limit"])}
    kept = {}
    for kind in "ABC":
        versions = {author: ready[kind, author] for author in (False, True) if (kind, author) in ready}
        if versions:
            author = max(versions, key=lambda a: versions[a]["recall"][DECEMBER])
            if False in versions and (versions[False]["recall"][DECEMBER]
                                      >= versions[author]["recall"][DECEMBER] - MARGIN):
                author = False
            kept[kind, author] = float(np.mean(list(versions[author]["recall"].values())))
    if not kept:
        return None
    highest = max(kept.values())
    return next(key for key, recall in kept.items() if recall >= highest - MARGIN)


def at_limit(label: np.ndarray, score: np.ndarray, limit: float) -> dict:
    flagged = score >= limit
    right = int((flagged & (label == 1)).sum())
    return {"flagged": float(flagged.mean()), "precision": right / int(flagged.sum()) if flagged.any() else None,
            "recall": right / int(label.sum())}


def choose(periods: dict[str, tuple[pd.DataFrame, pd.DataFrame]]) -> dict | None:
    results = {key: add_limits(entry, periods) for key, entry in evaluate(periods).items()}
    rules = {"scores": {p: SimpleRule().fit(learn, learn[LABEL].to_numpy(int)).score(check)
                        for p, (learn, check) in periods.items()}}
    rule = add_limits(rules, periods)
    chosen = decide(results)
    sizes = {p: {"PRs to learn from": len(learn), "PRs to check": len(check), "repositories": check["repo_id"].nunique(),
                 "largest repository": float(check["repo_id"].value_counts(normalize=True).iloc[0]),
                 "not merged": float(check[LABEL].mean())} for p, (learn, check) in periods.items()}
    everyone = {"Simple rule": rule} | {name_of(*key): r for key, r in results.items()}
    parts = ["# Choose the model for the replay test", table(sizes), "## Recall at 60% precision, best limit for each period"]
    parts.append(table({n: {f"recall, {p}": r["recall"][p] for p in periods}
                        | {"mean": float(np.mean(list(r["recall"].values())))} for n, r in everyone.items()}))
    parts.append("Limits:\n\n" + "\n".join(f"- {n}: " + ", ".join(f"{r['limits'][p]:.4f} in {p}" for p in periods)
                                          for n, r in everyone.items()))
    for period, (_, check) in periods.items():
        label = check[LABEL].to_numpy(int)
        parts.append(f"## {period}, with the shared limit\n\n" + table(
            {n: at_limit(label, r["scores"][period], r["limit"]) for n, r in everyone.items()}))
        other = next(p for p in periods if p != period)
        parts.append(f"## {period}, with the limit of {other} only\n\n" + table(
            {n: at_limit(label, r["scores"][period], r["limits"][other]) for n, r in everyone.items()}))
    settings = None
    if chosen:
        settings = {"kind": chosen[0], "author_facts": chosen[1], "arguments": list(results[chosen]["arguments"]),
                    "limit": results[chosen]["limit"], "rule_limit": rule["limit"] if np.isfinite(rule["limit"]) else None}
        parts.append("## Chosen: " + name_of(*chosen))
    else:
        parts.append("## No candidate reaches 60% precision in both periods")
    parts.append("```json\n" + json.dumps(settings, indent=1) + "\n```")
    write("replay_choice.md", parts)
    return settings


def gap_cost(periods: dict, full: pd.DataFrame) -> str:
    """How much do the author facts suffer from the gap? For the report only. The choice does not use it."""
    learn, check = periods[DECEMBER]
    label, rows = check[LABEL].to_numpy(int), {}
    whole = check.drop(columns=AUTHOR).merge(full, on="pr_id", how="left", validate="1:1")
    for kind in "ABC":
        model = Model(kind, True, SIZES[0], 15, 400, 300).fit(learn, learn[LABEL].to_numpy(int))
        rows[kind] = {name: best_limit(label, model.score(data), GOAL)[1]
                      for name, data in (("full history", whole), ("with the gap", check))}
    changed = (whole[AUTHOR].fillna(-1).to_numpy() != check[AUTHOR].fillna(-1).to_numpy()).any(axis=1).mean()
    return (f"## What the gap in the author history costs, December 2025\n\nThe gap changes an author fact of {changed:.1%} "
            "of the PRs. Recall at 60% precision, all with the settings 15, 400, 300:\n\n" + table(rows))


class Locked:
    """The saved model. It needs no training data."""

    def __init__(self, saved: dict):
        self.saved = saved
        self.booster = lgb.Booster(model_str=saved["booster"])
        self.model = Model(saved["kind"], saved["author_facts"], *saved["arguments"])
        self.model.boosted.model, self.model.boosted.words = self.booster, saved["words"]
        if self.model.size:
            self.model.mean = np.array(saved["mean"], np.float32)
            self.model.components = np.array(saved["components"], np.float32)
        if self.model.boosted.features != saved["features"]:
            raise SystemExit("Stop: the feature list changed after the model was locked.")

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        return self.model.score(frame)

    def rule(self, frame: pd.DataFrame) -> np.ndarray:
        rule = SimpleRule()
        rule.average = self.saved["rule_average"]
        return rule.score(frame)


def lock(frame: pd.DataFrame, excluded: set[int], settings: dict) -> bytes:
    learn = frame[~frame["repo_id"].isin(excluded)]
    label = learn[LABEL].to_numpy(int)
    model = Model(settings["kind"], settings["author_facts"], *settings["arguments"]).fit(learn, label)
    saved = settings | {
        "learned_from": len(learn), "first_opened": str(learn["opened_at"].min()), "last_opened": str(learn["opened_at"].max()),
        "rule_average": float(label.mean()), "features": model.boosted.features, "words": model.boosted.words,
        "booster": model.boosted.model.model_to_string()}
    if model.size:
        saved |= {"mean": [float(f"{x:.9g}") for x in model.mean],
                  "components": [[float(f"{x:.9g}") for x in row] for row in model.components]}
    sample = learn.iloc[:: max(1, len(learn) // 5000)]
    data = gzip.compress(json.dumps(saved).encode(), mtime=0)
    again = Locked(json.loads(gzip.decompress(data))).score(sample)
    print(f"Learned from {len(learn):,} PRs. Largest difference after saving: {np.abs(again - model.score(sample)).max():.2e}")
    if np.abs(again - model.score(sample)).max() > 1e-9:
        raise SystemExit("Stop: the saved model does not give the same scores.")
    return data


def read_locked() -> Locked:
    return Locked(json.loads(gzip.decompress(LOCKED.read_bytes())))


def main() -> None:
    path = os.environ.get("PR_TRIAGE_DUCKDB", str(ROOT / "data" / "pr_triage.duckdb"))
    with duckdb.connect(path, read_only=True) as con:
        frame = known_opening(con)
        excluded = excluded_repositories(con)
        if "--lock" not in sys.argv:
            periods = {name: make_period(frame, dates, author_history(con, dates[1], dates[2], dates[3]),
                                         similar_repositories(con, dates[1]), excluded)
                       for name, dates in PERIODS.items()}
            choose(periods)
            print("\n" + gap_cost(periods, author_history(con, *PERIODS[DECEMBER][1:3], None)))
            return
    data = lock(frame, excluded, json.loads(CHOICE.read_text()))
    print("sha256", hashlib.sha256(data).hexdigest())
    text = base64.b64encode(data).decode()
    for i in range(0, len(text), 4000):
        print("MODEL", text[i:i + 4000])


if __name__ == "__main__":
    main()
