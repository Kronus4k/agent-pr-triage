"""Compare a simple rule, logistic regression and LightGBM. The plan is in docs/specs/3-first-model.md."""
import json
import os
import pathlib
import platform

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from pr_triage.features import CATEGORIES, FEATURES
from pr_triage.settings import LABEL_WINDOW_DAYS, ROOT

MIN_PRECISION = 0.80
SEED = 7
CHOOSE = ("2025-08-02", "2025-10-01", "2025-11-02")  # learn before, check from, check until
TEST = ("2025-11-02", "2026-01-01", "2026-01-31")
NUMBERS = [f for f in FEATURES if f not in CATEGORIES]
LABEL = "is_not_merged"


def split(frame: pd.DataFrame, dates: tuple[str, str, str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return the PRs to learn from and the PRs to check. Every label must be known before the check starts."""
    learn_end, start, end = (pd.Timestamp(d) for d in dates)
    if learn_end + pd.Timedelta(days=LABEL_WINDOW_DAYS) > start:
        raise ValueError("The training labels are not known yet when the check period starts.")
    opened = frame["opened_at"]
    return frame[opened < learn_end], frame[(opened >= start) & (opened < end)]


def best_limit(label: np.ndarray, score: np.ndarray) -> tuple[float, float]:
    """Return the warning limit with the highest recall at the wanted precision. Also return that recall."""
    order = np.argsort(-score, kind="stable")
    score, label = score[order], label[order]
    hits = np.cumsum(label)
    last_of_tie = np.append(score[1:] != score[:-1], True)  # equal scores get a warning together
    good = last_of_tie & (hits / np.arange(1, len(label) + 1) >= MIN_PRECISION)
    if not good.any():
        return float("inf"), 0.0
    place = np.flatnonzero(good)[-1]
    return float(score[place]), float(hits[place] / label.sum())


def measure(label: np.ndarray, score: np.ndarray, limit: float) -> dict:
    warned = score >= limit
    right = int((warned & (label == 1)).sum())
    return {
        "PRs": len(label), "not merged": float(label.mean()), "warned": float(warned.mean()),
        "precision": right / warned.sum() if warned.any() else None,
        "recall": right / label.sum() if label.any() else None,
        "recall at 80% precision": best_limit(label, score)[1],
        "average precision": float(average_precision_score(label, score)),
    }


class SimpleRule:
    """Share of earlier agent PRs in the repository that were not merged, pulled towards the average by 5 PRs."""

    def fit(self, frame: pd.DataFrame, label: np.ndarray) -> "SimpleRule":
        self.average = float(np.mean(label))
        return self

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        ended = (frame["repo_opened"] - frame["repo_still_open"]).to_numpy(float)
        not_merged = ended * (1 - frame["repo_merged_share"].fillna(0).to_numpy(float))
        return (not_merged + 5 * self.average) / (ended + 5)


class Logistic:
    def __init__(self, penalty: float):
        numbers = make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                                FunctionTransformer(lambda x: np.log1p(np.clip(x, 0, None))), StandardScaler())
        words = OneHotEncoder(min_frequency=100, handle_unknown="infrequent_if_exist")
        self.model = make_pipeline(ColumnTransformer([("n", numbers, NUMBERS), ("w", words, CATEGORIES)]),
                                   LogisticRegression(alpha=penalty, max_iter=3000))

    def fit(self, frame: pd.DataFrame, label: np.ndarray) -> "Logistic":
        self.model.fit(frame[FEATURES], label)
        return self

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        return self.model.predict_proba(frame[FEATURES])[:, 1]


class Boosted:
    def __init__(self, leaves: int, smallest_leaf: int, rounds: int):
        self.rounds = rounds
        self.settings = {
            "objective": "binary", "learning_rate": 0.03, "num_leaves": leaves, "min_data_in_leaf": smallest_leaf,
            "feature_fraction": 0.7, "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 5.0,
            "seed": SEED, "deterministic": True, "force_row_wise": True, "verbosity": -1}

    def prepare(self, frame: pd.DataFrame) -> pd.DataFrame:
        data = frame[FEATURES].copy()
        for name, known in self.words.items():
            data[name] = pd.Categorical(data[name].where(data[name].isin(known)), categories=known)
        return data

    def fit(self, frame: pd.DataFrame, label: np.ndarray) -> "Boosted":
        self.words = {}
        for name in CATEGORIES:
            counts = frame[name].value_counts()
            self.words[name] = sorted(counts[counts >= 100].index)
        self.model = lgb.train(self.settings, lgb.Dataset(self.prepare(frame), label), num_boost_round=self.rounds)
        return self

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        return self.model.predict(self.prepare(frame))


def candidates() -> dict[str, list]:
    return {
        "Simple rule": [(SimpleRule, ())],
        "Logistic regression": [(Logistic, (c,)) for c in (100.0, 10.0, 1.0)],
        "LightGBM": [(Boosted, (leaves, smallest, rounds)) for leaves in (15, 63) for smallest in (50, 400)
                     for rounds in (100, 300, 600)],
    }


def choose(frame: pd.DataFrame, options: dict[str, list]) -> dict[str, dict]:
    """Step 1: pick the settings by average precision, then the warning limit, on the check period of October."""
    learn, check = split(frame, CHOOSE)
    label = check[LABEL].to_numpy(int)
    chosen = {}
    for name, settings in options.items():
        best = None
        for kind, arguments in settings:
            score = kind(*arguments).fit(learn, learn[LABEL].to_numpy(int)).score(check)
            quality = average_precision_score(label, score)
            print(f"choose {name} {arguments}: average precision {quality:.4f},"
                  f" recall at 80% precision {best_limit(label, score)[1]:.4f}")
            if best is None or quality > best["quality"]:
                best = {"quality": quality, "kind": kind, "arguments": arguments, "limit": best_limit(label, score)[0]}
        chosen[name] = best
    return chosen


def ranges(label: np.ndarray, groups: np.ndarray, scores: dict[str, np.ndarray], limits: dict[str, float],
           draws: int = 500) -> dict:
    """Draw repositories many times. Return 95% ranges for each model and for the differences."""
    rng = np.random.default_rng(SEED)
    _, codes = np.unique(groups, return_inverse=True)
    rows_of = np.split(np.argsort(codes, kind="stable"), np.cumsum(np.bincount(codes))[:-1])
    names = list(scores)
    samples = {name: {"precision": [], "recall": [], "recall at 80% precision": []} for name in names}
    for _ in range(draws):
        rows = np.concatenate([rows_of[i] for i in rng.integers(0, len(rows_of), len(rows_of))])
        for name in names:
            y, s = label[rows], scores[name][rows]
            warned = s >= limits[name]
            right = (warned & (y == 1)).sum()
            samples[name]["precision"].append(right / max(warned.sum(), 1))
            samples[name]["recall"].append(right / y.sum())
            samples[name]["recall at 80% precision"].append(best_limit(y, s)[1])

    def interval(values: list) -> tuple[float, float]:
        low, high = np.percentile(values, [2.5, 97.5])
        return float(low), float(high)

    result = {name: {m: interval(v) for m, v in measures.items()} for name, measures in samples.items()}
    last = names[-1]
    result["difference"] = {
        name: interval(np.subtract(samples[last]["recall at 80% precision"], samples[name]["recall at 80% precision"]))
        for name in names[:-1]}
    return result


def table(rows: dict[str, dict]) -> str:
    def cell(value: object) -> str:
        if value is None:
            return "none"
        return f"{value:.1%}" if isinstance(value, float) else f"{value:,}"

    header = list(next(iter(rows.values())))
    lines = ["| | " + " | ".join(header) + " |", "|" + " --- |" * (len(header) + 1)]
    return "\n".join(lines + [f"| {k} | " + " | ".join(cell(v[h]) for h in header) + " |" for k, v in rows.items()])


def load() -> pd.DataFrame:
    path = os.environ.get("PR_TRIAGE_DUCKDB", str(ROOT / "data" / "pr_triage.duckdb"))
    with duckdb.connect(path, read_only=True) as con:
        frame = con.execute(f"""SELECT pr_id, repo_id, opened_at, {LABEL}, {', '.join(FEATURES)}
            FROM features.pr_features WHERE label_is_known ORDER BY pr_id""").df()
    frame[NUMBERS] = frame[NUMBERS].astype(float)
    for name in CATEGORIES:
        frame[name] = frame[name].astype(object).where(frame[name].notna(), "unknown")
    return frame


def main() -> None:
    frame = load()
    chosen = choose(frame, candidates())
    learn, test = split(frame, TEST)
    label = test[LABEL].to_numpy(int)
    print(f"\nfinal: learn from {len(learn):,} PRs, test on {len(test):,} PRs in {test['repo_id'].nunique():,} repositories")

    scores, limits, models = {}, {}, {}
    for name, best in chosen.items():
        models[name] = best["kind"](*best["arguments"]).fit(learn, learn[LABEL].to_numpy(int))
        scores[name], limits[name] = models[name].score(test), best["limit"]
        print(f"{name}: settings {best['arguments']}, warning limit {best['limit']:.4f}")

    parts = ["# First model numbers", "## Test on January 2026"]
    always = measure(label, np.ones(len(label)), 0.5)
    parts.append(table({"Warn always": always} | {n: measure(label, scores[n], limits[n]) for n in scores}))

    spread = ranges(label, test["repo_id"].to_numpy(), scores, limits)
    parts.append("## 95% ranges\n\n" + "\n".join(f"- {n}: {json.dumps(v)}" for n, v in spread.items()))

    unseen = ~test["repo_id"].isin(learn["repo_id"]).to_numpy()
    groups = {"repositories in the training data": ~unseen, "repositories not in the training data": unseen,
              "repositories without an earlier agent PR": (test["repo_opened"] == 0).to_numpy()}
    groups |= {f"agent {a}": (test["agent"] == a).to_numpy() for a in sorted(test["agent"].unique())}
    largest = test["repo_id"].value_counts()
    print(f"largest repository: {largest.iloc[0]:,} PRs, top 10: {largest.iloc[:10].sum():,} PRs")
    groups["without the 10 largest repositories"] = ~test["repo_id"].isin(largest.index[:10]).to_numpy()
    for name in scores:
        rows = {g: measure(label[mask], scores[name][mask], limits[name]) for g, mask in groups.items() if mask.any()}
        parts.append(f"## Groups: {name}\n\n" + table(rows))

    gain = pd.Series(models["LightGBM"].model.feature_importance("gain"), FEATURES).sort_values(ascending=False)
    parts.append("## Most used features in LightGBM\n\n| feature | share of gain |\n| --- | --- |\n" +
                 "\n".join(f"| {n} | {v / gain.sum():.1%} |" for n, v in gain.head(12).items()))
    parts.append(f"Python {platform.python_version()}, LightGBM {lgb.__version__}, seed {SEED}")
    out = pathlib.Path("out")
    out.mkdir(exist_ok=True)
    (out / "first_model.md").write_text("\n\n".join(parts) + "\n")
    print("\n" + "\n\n".join(parts))


if __name__ == "__main__":
    main()
