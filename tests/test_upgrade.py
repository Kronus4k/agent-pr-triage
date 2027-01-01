import duckdb
import numpy as np
import pandas as pd
import pytest
from test_train import invent

from pr_triage import embed, upgrade
from pr_triage.features import CATEGORIES, FEATURES, TEXT_CATEGORIES, TEXT_FEATURES
from pr_triage.train import CHOOSE, LABEL, TEST, split


class FakeModel:
    """One number for each text: its length. Shows that every PR gets its own numbers."""

    def embed(self, texts, batch_size):
        for text in texts:
            yield np.array([len(text), 1.0], np.float32)


class FakeFoundation(upgrade.Foundation):
    def make(self):
        class Model:
            def fit(self, data, label):
                assert len(data) == len(label) <= 300
                return self

            def predict_proba(self, data):
                share = 1 - data["repo_merged_share"].fillna(0.5).to_numpy()
                return np.column_stack([1 - share, share])
        return Model()


@pytest.fixture
def frame(monkeypatch, tmp_path):
    rng = np.random.default_rng(2)
    data = invent(6000)
    for name in TEXT_FEATURES:
        data[name] = rng.integers(0, 5, len(data)).astype(float)
    data["title_kind"] = rng.choice(["fix", "feat", "none"], len(data))
    data["pr_id"] = np.arange(len(data)) + 1
    data[upgrade.VECTORS] = np.arange(len(data))
    vectors = rng.normal(size=(len(data), 8))
    vectors[:, 0] += data[LABEL] * 6  # the text says how the PR ends
    monkeypatch.setattr(upgrade.WithVectors, "vectors", vectors.astype(np.float16))
    monkeypatch.setitem(upgrade.OPTIONS, upgrade.D, (FakeFoundation, [("newest", 300), ("random", 300)]))
    monkeypatch.setitem(upgrade.OPTIONS, upgrade.C, (upgrade.WithVectors, [(2, 7, 50, 30)]))
    for name in (upgrade.A, upgrade.B):
        monkeypatch.setitem(upgrade.OPTIONS, name, (upgrade.OPTIONS[name][0], [(7, 50, 20), (7, 50, 40)]))
    monkeypatch.chdir(tmp_path)
    return data


def test_both_steps_run(frame, tmp_path):
    settings = upgrade.choose(pd.concat(split(frame, CHOOSE)), "left out")
    assert list(settings) == [upgrade.RULE, upgrade.A, upgrade.B, upgrade.C, upgrade.D,
                              upgrade.B_SMALL]
    assert settings[upgrade.B_SMALL]["arguments"][:2] == settings[upgrade.D]["arguments"]
    upgrade.final(pd.concat(split(frame, TEST)), "left out", settings)
    report = (tmp_path / "out" / "upgrade.md").read_text()
    assert "nan" not in report
    line = next(line for line in report.splitlines() if line.startswith(f"| {upgrade.C} | {upgrade.B} |"))
    assert line.endswith("| better |")  # the invented text knows the ending


def test_pca_learns_only_from_the_past(frame):
    learn, check = split(frame, TEST)
    first = upgrade.WithVectors(2, 7, 50, 20).fit(learn, learn[LABEL].to_numpy())
    changed = upgrade.WithVectors.vectors.copy()
    changed[check[upgrade.VECTORS]] *= 100
    upgrade.WithVectors.vectors = changed
    second = upgrade.WithVectors(2, 7, 50, 20).fit(learn, learn[LABEL].to_numpy())
    assert np.allclose(first.pca.components_, second.pca.components_)


def test_the_newest_examples_are_used(frame):
    learn, _ = split(frame, TEST)
    model = FakeFoundation("newest", 300)
    seen = []
    model.prepare = lambda rows: seen.append(rows) or rows
    labels = []

    class Model:
        def fit(self, data, label):
            labels.extend(label)

    model.make = Model
    mixed = learn.sample(frac=1, random_state=1)
    model.fit(mixed, mixed[LABEL].to_numpy())
    assert labels == seen[0][LABEL].tolist()  # each example keeps its own ending
    assert seen[0]["opened_at"].min() >= learn["opened_at"].sort_values().iloc[-300]


def test_a_model_against_itself_is_not_better(frame):
    label = frame[LABEL].to_numpy()
    score = np.random.default_rng(1).random(len(label)) + label * 0.3
    scores = {"x": score, "y": score.copy()}
    samples = upgrade.draw(label, frame["repo_id"].to_numpy(), scores, {"x": 1.0, "y": 1.0}, draws=20)
    results = {name: {"recall at 80% precision": 0.5} for name in scores}
    assert "not clearly better" in upgrade.comparison(samples, results, [("x", "y")])


def make_database(path, texts):
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        con.execute("""CREATE OR REPLACE TABLE raw.opening_text(pr_id BIGINT, status VARCHAR, title VARCHAR,
            body VARCHAR, is_draft BOOLEAN)""")
        con.executemany("INSERT INTO raw.opening_text VALUES (?, ?, ?, ?, false)", texts)


def test_embeddings_belong_to_their_pr(tmp_path):
    database, folder = tmp_path / "x.duckdb", tmp_path / "e"
    make_database(database, [(3, "found", "abc", "x" * 9), (1, "found", "a", ""), (2, "not found", None, None)])
    embed.embed(str(database), folder, FakeModel())
    make_database(database, [(3, "found", "abc", "x" * 9), (1, "found", "a", ""), (9, "found", "abcd", "x" * 5000)])
    embed.embed(str(database), folder, FakeModel())
    ids, vectors = embed.read(folder)
    assert dict(zip(ids.tolist(), vectors[:, 0].tolist(), strict=True)) == {3: 13, 1: 2, 9: 5 + embed.CHARACTERS}


def test_load_keeps_only_known_openings(monkeypatch, tmp_path):
    frame = invent(2000)[["repo_id", "opened_at", LABEL, *FEATURES]].assign(pr_id=np.arange(2000) + 1)
    monkeypatch.setattr(upgrade, "load", lambda: frame)
    database = tmp_path / "x.duckdb"
    make_database(database, [(int(i), "found" if i % 3 else "not found", "t" * int(i), "") for i in frame["pr_id"]])
    with duckdb.connect(str(database)) as con:
        columns = ", ".join("'fix' title_kind" if n in TEXT_CATEGORIES else f"1 {n}" for n in TEXT_FEATURES)
        con.execute(f"""CREATE SCHEMA features; CREATE TABLE features.pr_text_features AS SELECT pr_id, {columns}
            FROM raw.opening_text WHERE status = 'found'""")
    monkeypatch.setenv("PR_TRIAGE_DUCKDB", str(database))
    monkeypatch.setattr(embed, "FOLDER", tmp_path / "e")
    embed.embed(str(database), tmp_path / "e", FakeModel())
    result, left_out = upgrade.load_all(CHOOSE)
    assert (result["pr_id"] % 3 != 0).all()
    assert result["opened_at"].max() < pd.Timestamp(CHOOSE[2])
    assert "left out" in left_out
    # The fake model returns the text length, which is the PR number and a line end.
    numbers = upgrade.WithVectors.vectors[result[upgrade.VECTORS]][:, 0]
    assert (numbers == (result["pr_id"] + 1).to_numpy(np.float16)).all()
    assert set(upgrade.WIDE) <= set(result)
    assert set(upgrade.WIDE_CATEGORIES) == {*CATEGORIES, "title_kind"}


def test_an_unfinished_collection_stops_the_run(monkeypatch, tmp_path):
    frame = invent(2000)[["repo_id", "opened_at", LABEL, *FEATURES]].assign(pr_id=np.arange(2000) + 1)
    monkeypatch.setattr(upgrade, "load", lambda: frame)
    database = tmp_path / "x.duckdb"
    make_database(database, [(int(i), "found", "t", "b") for i in frame["pr_id"] if i % 20])
    with duckdb.connect(str(database)) as con:
        columns = ", ".join("'fix' title_kind" if n in TEXT_CATEGORIES else f"1 {n}" for n in TEXT_FEATURES)
        con.execute(f"CREATE SCHEMA features; CREATE TABLE features.pr_text_features AS SELECT pr_id, {columns} FROM raw.opening_text")
    monkeypatch.setenv("PR_TRIAGE_DUCKDB", str(database))
    monkeypatch.setattr(embed, "FOLDER", tmp_path / "e")
    embed.embed(str(database), tmp_path / "e", FakeModel())
    with pytest.raises(SystemExit, match="Finish the collection"):
        upgrade.load_all(CHOOSE)
