"""Test text facts, text embeddings and a foundation model. The plan is in docs/specs/3b-model-upgrade.md.

python -m pr_triage.upgrade          choose settings on October 2025. Does not touch the test period.
python -m pr_triage.upgrade --final  read the committed settings and run the final test on January 2026.
"""
import json
import os
import sys
import time

import duckdb
import numpy as np
import pandas as pd
from sklearn.decomposition import PCA
from sklearn.metrics import average_precision_score

from pr_triage import embed
from pr_triage.features import CATEGORIES, FEATURES, TEXT_CATEGORIES, TEXT_FEATURES
from pr_triage.settings import ROOT
from pr_triage.train import (
    CHOOSE,
    LABEL,
    SEED,
    TEST,
    Boosted,
    SimpleRule,
    best_limit,
    load,
    measure,
    split,
    table,
    trade_off,
    verdict,
    write,
)

SETTINGS = ROOT / "models" / "upgrade.json"
A, B, C, D, RULE = "A history", "B with text facts", "C with embeddings", "D TabICLv2", "Simple rule"
B_SMALL = "B on the examples of D"
BUILDS_ON = [(B, A), (C, B), (D, B), (C, A), (D, A), (D, B_SMALL)]
MIN_ASKED = 0.99
WIDE = FEATURES + TEXT_FEATURES
WIDE_CATEGORIES = CATEGORIES + TEXT_CATEGORIES
VECTORS = "vector_row"  # the row number in the embedding file


class WithVectors:
    """LightGBM with the features of B and the embeddings. PCA learns only from the PRs to learn from."""

    vectors: np.ndarray = np.empty((0, 0))  # set by load_all

    def __init__(self, size: int, *boosted: int):
        self.names = [f"meaning_{i}" for i in range(size)]
        self.size = size
        self.boosted = Boosted(*boosted, features=WIDE + self.names, categories=WIDE_CATEGORIES)

    def add(self, frame: pd.DataFrame) -> pd.DataFrame:
        numbers = self.pca.transform(self.vectors[frame[VECTORS]].astype(np.float32))
        return pd.concat([frame[WIDE], pd.DataFrame(numbers, frame.index, self.names)], axis=1)

    def fit(self, frame: pd.DataFrame, label: np.ndarray) -> "WithVectors":
        self.pca = PCA(self.size, random_state=SEED).fit(self.vectors[frame[VECTORS]].astype(np.float32))
        self.boosted.fit(self.add(frame), label)
        return self

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        return self.boosted.score(self.add(frame))


def pick(frame: pd.DataFrame, which: str, examples: int) -> np.ndarray:
    """Row numbers of the examples for the foundation model."""
    if which == "newest":
        return np.argsort(frame["opened_at"].to_numpy(), kind="stable")[-examples:]
    return np.random.default_rng(SEED).choice(len(frame), min(examples, len(frame)), replace=False)


class SmallBoosted:
    """LightGBM that learns only from the examples of the foundation model. Separates the model from the data size."""

    def __init__(self, which: str, examples: int, *boosted: int):
        self.which, self.examples = which, examples
        self.boosted = boosted_wide(*boosted)

    def fit(self, frame: pd.DataFrame, label: np.ndarray) -> "SmallBoosted":
        rows = pick(frame, self.which, self.examples)
        self.boosted.fit(frame.iloc[rows], label[rows])
        return self

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        return self.boosted.score(frame)


class Foundation:
    """TabICLv2 reads some PRs with their endings as examples. It does not train."""

    def __init__(self, which: str, examples: int):
        self.which, self.examples = which, examples

    def make(self):
        from tabicl import TabICLClassifier

        return TabICLClassifier(n_estimators=2, device="cpu", random_state=SEED, n_jobs=os.cpu_count(),
                                checkpoint_version="tabicl-classifier-v2-20260212.ckpt", batch_size=1)

    def fit(self, frame: pd.DataFrame, label: np.ndarray) -> "Foundation":
        rows = pick(frame, self.which, self.examples)
        # Rare words get one shared name, as in LightGBM.
        self.words = {n: set(frame[n].value_counts().loc[lambda c: c >= 100].index) for n in WIDE_CATEGORIES}
        self.model = self.make().fit(self.prepare(frame.iloc[rows]), label[rows])
        return self

    def prepare(self, frame: pd.DataFrame) -> pd.DataFrame:
        data = frame[WIDE].copy()
        for name, known in self.words.items():
            data[name] = data[name].where(data[name].isin(known), "other").astype(str)
        return data

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        data = self.prepare(frame)
        return np.concatenate([self.model.predict_proba(data.iloc[i:i + 10000])[:, 1]
                               for i in range(0, len(data), 10000)])


def boosted_history(*arguments: int) -> Boosted:
    return Boosted(*arguments)


def boosted_wide(*arguments: int) -> Boosted:
    return Boosted(*arguments, features=WIDE, categories=WIDE_CATEGORIES)


TREES = [(leaves, smallest, rounds) for leaves in (15, 63) for smallest in (50, 400) for rounds in (100, 300, 600)]
OPTIONS = {
    RULE: (SimpleRule, [()]),
    A: (boosted_history, TREES),
    B: (boosted_wide, TREES),
    C: (WithVectors, [(size, *trees) for size in (16, 48) for trees in TREES]),
    D: (Foundation, [("newest", 10000), ("random", 10000)]),
    B_SMALL: (SmallBoosted, None),  # the same examples as the chosen D
}


def load_all(dates: tuple[str, str, str]) -> tuple[pd.DataFrame, str]:
    """PRs with a known label and a known opening state. Also a table about the PRs that are left out.

    Only PRs of the given periods are returned, so choosing the settings cannot see the test.
    """
    frame = load()
    path = os.environ.get("PR_TRIAGE_DUCKDB", str(ROOT / "data" / "pr_triage.duckdb"))
    with duckdb.connect(path, read_only=True) as con:
        facts = con.execute(f"SELECT pr_id, {', '.join(TEXT_FEATURES)} FROM features.pr_text_features").df()
        asked = con.execute("SELECT pr_id, status FROM raw.opening_text").df()
    numbers = [name for name in TEXT_FEATURES if name not in TEXT_CATEGORIES]
    facts[numbers] = facts[numbers].astype(float)
    ids, WithVectors.vectors = embed.read(embed.FOLDER)
    facts = facts.merge(pd.DataFrame({"pr_id": ids, VECTORS: np.arange(len(ids))}), on="pr_id", validate="1:1")
    lines = []
    for part, rows in zip(("learn", "check"), split(frame, dates), strict=True):
        share = rows["pr_id"].isin(asked["pr_id"]).mean()
        if share < MIN_ASKED:
            raise SystemExit(f"Stop: GitHub was asked for only {share:.1%} of the PRs. Finish the collection first.")
        known = rows["pr_id"].isin(facts["pr_id"])
        lines.append({"period": part, "PRs": len(rows), "asked": int(rows["pr_id"].isin(asked["pr_id"]).sum()),
                      "known opening": int(known.sum()), "not merged, known": float(rows.loc[known, LABEL].mean()),
                      "not merged, left out": float(rows.loc[~known, LABEL].mean()) if (~known).any() else None})
    left_out = table({line.pop("period"): line for line in lines})
    frame = pd.concat(split(frame, dates))
    return frame.merge(facts, on="pr_id", validate="1:1").sort_values("pr_id", ignore_index=True), left_out


def choose(frame: pd.DataFrame, left_out: str) -> dict:
    learn, check = split(frame, CHOOSE)
    y_learn, y_check = learn[LABEL].to_numpy(int), check[LABEL].to_numpy(int)
    settings, scores = {}, {}
    for name, (make, options) in OPTIONS.items():
        if options is None:
            options = [(*settings[D]["arguments"], *trees) for trees in TREES]
        best = -1.0
        for arguments in options:
            start = time.time()
            score = make(*arguments).fit(learn, y_learn).score(check)
            quality = average_precision_score(y_check, score)
            print(f"{name} {arguments}: average precision {quality:.4f}, recall at 80% precision "
                  f"{best_limit(y_check, score)[1]:.4f}, {time.time() - start:.0f} s", flush=True)
            if quality > best:
                best, scores[name] = quality, score
                settings[name] = {"arguments": list(arguments), "limit": best_limit(y_check, score)[0]}
        print("chosen", name, json.dumps(settings[name]), flush=True)  # a later failure must not lose this
    rows = {name: measure(y_check, score, settings[name]["limit"]) for name, score in scores.items()}
    write("upgrade_choose.md", [
        "# Choose on October 2025", left_out, f"Learn from {len(learn):,} PRs.", table(rows), trade_off(y_check, scores),
        "These numbers are too good, because the settings were chosen on the same PRs.",
        "```json\n" + json.dumps(settings, indent=1) + "\n```"])
    return settings


def draw(label: np.ndarray, groups: np.ndarray, scores: dict[str, np.ndarray], limits: dict[str, float],
         draws: int = 500) -> dict[str, dict[str, np.ndarray]]:
    """Draw repositories many times. All models see the same draws, so their differences can be compared."""
    rng = np.random.default_rng(SEED)
    _, codes = np.unique(groups, return_inverse=True)
    rows_of = np.split(np.argsort(codes, kind="stable"), np.cumsum(np.bincount(codes))[:-1])
    samples: dict = {name: {"main": [], "precision": [], "recall": []} for name in scores}
    for _ in range(draws):
        rows = np.concatenate([rows_of[i] for i in rng.integers(0, len(rows_of), len(rows_of))])
        y = label[rows]
        for name, score in scores.items():
            result = score[rows] >= limits[name]
            right = (result & (y == 1)).sum()
            samples[name]["main"].append(best_limit(y, score[rows])[1])
            samples[name]["precision"].append(right / result.sum() if result.any() else np.nan)
            samples[name]["recall"].append(right / y.sum())
    return {name: {key: np.array(values) for key, values in parts.items()} for name, parts in samples.items()}


def interval(values: np.ndarray) -> tuple[float, float]:
    if np.isnan(values).all():
        return float("nan"), float("nan")
    low, high = np.nanpercentile(values, [2.5, 97.5])
    return float(low), float(high)


def comparison(samples: dict, results: dict, pairs: list[tuple[str, str]]) -> str:
    lines = ["| model | against | difference in recall at 80% precision | 95% range | verdict |", "|" + " --- |" * 5]
    for name, base in pairs:
        low, high = interval(samples[name]["main"] - samples[base]["main"])
        point = results[name]["recall at 80% precision"] - results[base]["recall at 80% precision"]
        lines.append(f"| {name} | {base} | {point:+.1%} | {low:+.1%} to {high:+.1%} | {verdict(point, low)} |")
    return "\n".join(lines)


def final(frame: pd.DataFrame, left_out: str, settings: dict) -> None:
    learn, test = split(frame, TEST)
    label = test[LABEL].to_numpy(int)
    scores, models = {}, {}
    for name, setting in settings.items():
        models[name] = OPTIONS[name][0](*setting["arguments"]).fit(learn, learn[LABEL].to_numpy(int))
        scores[name] = models[name].score(test)
        print(f"{name} done", flush=True)
    limits = {name: setting["limit"] for name, setting in settings.items()}
    results = {name: measure(label, scores[name], limits[name]) for name in scores}
    samples = draw(label, test["repo_id"].to_numpy(), scores, limits)
    parts = ["# Model upgrade: final test", left_out,
             f"Learn from {len(learn):,} PRs. Test on {len(test):,} PRs from January 2026 in {test['repo_id'].nunique():,} repositories.",
             "## All models\n\n" + table({"Warn always": measure(label, np.ones(len(label)), 0.5)} | results),
             "## What other precision levels give\n\n" + trade_off(label, scores)]
    lines = ["| model | recall at 80% precision | precision | recall |", "|" + " --- |" * 4]
    for name in scores:
        ranges = [interval(samples[name][key]) for key in ("main", "precision", "recall")]
        lines.append(f"| {name} | " + " | ".join(f"{low:.1%} to {high:.1%}" for low, high in ranges) + " |")
    parts.append("## 95% ranges\n\n" + "\n".join(lines))
    pairs = [pair for pair in BUILDS_ON if set(pair) <= set(scores)] + [(name, RULE) for name in scores if name != RULE]
    parts.append("## Decision rule\n\n" + comparison(samples, results, pairs) + "\n\nThe ranges come from drawing the test "
                 "repositories again. They do not cover a new training run.")
    unseen = ~test["repo_id"].isin(learn["repo_id"]).to_numpy()
    largest = test["repo_id"].value_counts().index[:10]
    groups = {"repositories in the training data": ~unseen, "repositories not in the training data": unseen,
              "repositories without an earlier agent PR": (test["repo_opened"] == 0).to_numpy(),
              "without the 10 largest repositories": ~test["repo_id"].isin(largest).to_numpy()}
    groups |= {f"agent {a}": (test["agent"] == a).to_numpy() for a in sorted(test["agent"].unique())}
    for name in scores:
        rows = {g: measure(label[mask], scores[name][mask], limits[name]) for g, mask in groups.items() if mask.any()}
        parts.append(f"## Groups: {name}\n\n" + table(rows))
    for name in (B, C):
        if name in models:
            model = getattr(models[name], "boosted", models[name])
            gain = pd.Series(model.model.feature_importance("gain"), model.features).sort_values(ascending=False)
            parts.append(f"## Most used features: {name}\n\n| feature | share of gain |\n| --- | --- |\n" +
                         "\n".join(f"| {n} | {v / gain.sum():.1%} |" for n, v in gain.head(15).items()))
    write("upgrade.md", parts)


def main() -> None:
    if "--final" in sys.argv:
        final(*load_all(TEST), json.loads(SETTINGS.read_text()))
    else:
        choose(*load_all(CHOOSE))


if __name__ == "__main__":
    main()
