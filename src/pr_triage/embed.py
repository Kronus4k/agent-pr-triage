"""Turn the title and the text at opening into numbers with a small open model. It runs on a laptop without a GPU."""
import hashlib
import os
import pathlib

import duckdb
import numpy as np

from pr_triage.settings import ROOT

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
CHARACTERS = 1500  # the model reads only the start of a text
# Another model or another length gets another folder, so old and new numbers cannot mix.
FOLDER = ROOT / "data" / "embeddings" / hashlib.sha256(f"{MODEL} {CHARACTERS}".encode()).hexdigest()[:12]


def model_input(title: str, body: str) -> str:
    return f"{title}\n{body[:CHARACTERS]}"


def embed(database: str, folder: pathlib.Path, model=None) -> None:
    """Save one row of numbers per PR. PRs that are in the folder already are not computed again."""
    folder.mkdir(parents=True, exist_ok=True)
    old_ids, old = read(folder) if (folder / "ids.npy").exists() else (np.empty(0, np.int64), None)
    with duckdb.connect(database, read_only=True) as con:
        rows = con.execute("SELECT pr_id, title, body FROM raw.opening_text WHERE status = 'found' ORDER BY pr_id").fetchall()
    known = set(old_ids.tolist())
    rows = [row for row in rows if row[0] not in known]
    print(f"{len(known):,} embeddings known, {len(rows):,} to compute", flush=True)
    if not rows:
        return
    if model is None:
        from fastembed import TextEmbedding

        model = TextEmbedding(MODEL, threads=os.cpu_count())
    # Texts of the same length go together, which saves time.
    rows.sort(key=lambda row: len(model_input(row[1], row[2])))
    vectors = np.empty((len(rows), 0), np.float16)
    for i, vector in enumerate(model.embed((model_input(title, body) for _, title, body in rows), batch_size=64)):
        if not vectors.shape[1]:
            vectors = np.empty((len(rows), len(vector)), np.float16)
        vectors[i] = vector
        if i % 20000 == 0:
            print(f"{i:,} done", flush=True)
    ids = np.array([row[0] for row in rows], np.int64)
    np.save(folder / "ids.npy", np.concatenate([old_ids, ids]))
    np.save(folder / "vectors.npy", vectors if old is None else np.concatenate([old, vectors]))


def read(folder: pathlib.Path) -> tuple[np.ndarray, np.ndarray]:
    return np.load(folder / "ids.npy"), np.load(folder / "vectors.npy")


def main() -> None:
    embed(os.environ.get("PR_TRIAGE_DUCKDB", str(ROOT / "data" / "pr_triage.duckdb")), FOLDER)


if __name__ == "__main__":
    main()
