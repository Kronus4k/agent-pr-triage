import numpy as np
import pandas as pd
import pytest

from pr_triage import train
from pr_triage.features import CATEGORIES, FEATURES


def invent(rows=3000, seed=1):
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame({name: rng.random(rows) * 10 for name in FEATURES})
    frame["repo_still_open"] = 0.0
    frame["repo_merged_share"] = rng.random(rows)
    frame.loc[:200, "repo_merged_share"] = np.nan
    for name in CATEGORIES:
        frame[name] = rng.choice(["a", "b", "unknown"], rows)
    frame["repo_id"] = rng.integers(0, 50, rows)
    frame["opened_at"] = pd.Timestamp("2025-06-01") + pd.to_timedelta(rng.integers(0, 244, rows), "D")
    frame["is_not_merged"] = (rng.random(rows) > frame["repo_merged_share"].fillna(0.5)).astype(int)
    return frame


def test_best_limit_finds_the_highest_recall():
    label = np.array([1, 1, 1, 1, 0, 1, 0, 0])
    score = np.array([0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2])
    # All of the first six: five right of six warnings is 83%. Seven warnings would give 71%.
    limit, recall = train.best_limit(label, score)
    assert (limit, recall) == (pytest.approx(0.35), 1.0)


def test_equal_scores_get_the_same_answer():
    # The first PR alone would be perfect, but its score is shared with four wrong ones.
    assert train.best_limit(np.array([1, 0, 0, 0, 0]), np.full(5, 0.7)) == (float("inf"), 0.0)


def test_the_limit_gives_the_promised_precision():
    rng = np.random.default_rng(3)
    label = (rng.random(5000) < 0.3).astype(int)
    score = np.round(label * 0.5 + rng.random(5000), 2)
    limit, recall = train.best_limit(label, score)
    result = train.measure(label, score, limit)
    assert result["precision"] >= 0.8
    assert result["recall"] == pytest.approx(recall)


def test_training_labels_are_known_before_the_check_starts():
    frame = invent()
    for dates in (train.CHOOSE, train.TEST):
        learn, check = train.split(frame, dates)
        assert learn["opened_at"].max() + pd.Timedelta(days=60) <= check["opened_at"].min()
    with pytest.raises(ValueError):
        train.split(frame, ("2025-12-01", "2026-01-01", "2026-01-31"))


def test_the_rule_moves_small_repositories_to_the_average():
    frame = pd.DataFrame({"repo_opened": [0, 1, 100], "repo_still_open": [0, 0, 0], "repo_merged_share": [np.nan, 0, 0]})
    score = train.SimpleRule().fit(frame, np.array([0, 0, 1, 1])).score(frame)
    assert score[0] == 0.5
    assert score[0] < score[1] < score[2]


@pytest.mark.parametrize("model", [train.Logistic(10.0), train.Boosted(15, 50, 30)])
def test_a_model_learns_and_accepts_new_words(model):
    frame = invent()
    learn, check = train.split(frame, train.TEST)
    check = check.assign(agent="never seen")
    score = model.fit(learn, learn["is_not_merged"].to_numpy()).score(check)
    assert np.isfinite(score).all()
    assert np.corrcoef(score, check["repo_merged_share"].fillna(0.5))[0, 1] < -0.5


def test_ranges_are_around_the_measured_value():
    frame = invent()
    label = frame["is_not_merged"].to_numpy()
    good = label * 0.3 + np.random.default_rng(1).random(len(label))
    scores = {"weak": np.random.default_rng(2).random(len(label)), "good": good}
    result = train.ranges(label, frame["repo_id"].to_numpy(), scores, {"weak": 0.5, "good": 1.0}, draws=50)
    assert result["difference"]["weak"][0] > 0
    low, high = result["good"]["recall"]
    assert low < train.measure(label, good, 1.0)["recall"] < high


def test_a_small_move_of_the_average_keeps_the_warnings_of_the_rule():
    frame = pd.DataFrame({"repo_opened": [20] * 50 + [0] * 50, "repo_still_open": 0, "repo_merged_share":
                          [0.05] * 50 + [np.nan] * 50})
    label = np.array([1] * 48 + [0] * 32 + [1] * 20)
    rule = train.SimpleRule().fit(frame, np.array([1, 0, 0]))
    limit, recall = train.best_limit(label, rule.score(frame))
    rule.average -= 0.01
    assert recall > 0.5
    assert (rule.score(frame) >= limit).sum() == 50


def test_a_model_that_never_warns_has_no_precision():
    label, score = np.array([1, 0, 0, 0]), np.array([0.1, 0.9, 0.8, 0.7])
    assert train.best_limit(label, score) == (float("inf"), 0.0)
    result = train.measure(label, score, float("inf"))
    assert result["precision"] is None
    assert result["recall"] == 0
    spread = train.ranges(label, np.array([1, 1, 2, 3]), {"a": score}, {"a": float("inf")}, draws=20)
    assert np.isnan(spread["a"]["precision"]).all()


def test_the_decision_needs_a_range_above_zero():
    assert train.verdict(0.03, 0.01) == "better"
    assert train.verdict(0.03, -0.01) == "not clearly better"


def test_both_steps_run(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(train, "candidates", lambda: {
        "Simple rule": [(train.SimpleRule, ())], "Logistic regression": [(train.Logistic, (10.0,))],
        "LightGBM": [(train.Boosted, (7, 50, 20))]})
    frame = invent(6000)
    settings = train.step_1(frame)
    assert "January" not in (tmp_path / "out" / "choose.md").read_text()
    train.step_2(frame, settings)
    report = (tmp_path / "out" / "first_model.md").read_text()
    assert "Decision rule" in report
    assert "nan" not in report


def test_a_lower_precision_never_gives_less_recall():
    rng = np.random.default_rng(5)
    label = (rng.random(2000) < 0.3).astype(int)
    score = label * 0.4 + rng.random(2000)
    recalls = [train.best_limit(label, score, level)[1] for level in (0.5, 0.6, 0.7, 0.8, 0.9)]
    assert recalls == sorted(recalls, reverse=True)
    assert recalls[0] > recalls[-1]
