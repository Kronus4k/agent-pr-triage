"""Milestone 0: measure the dataset before any model is built.

Writes out/data_check.md and keeps the dataset card next to it. The report holds counts and shares only, no names.
"""
import pathlib
import shutil

import duckdb
from huggingface_hub import hf_hub_download

from pr_triage.dataset import connect
from pr_triage.settings import DATASET_CUTOFF, LABEL_WINDOW_DAYS, RELEASE, REVISION

SOURCES = {"pull_request": "repositories with more than 100 stars", "all_pull_request": "all repositories"}

LOAD = """CREATE TABLE {name} AS SELECT id, agent, repo_id::BIGINT AS repo_id, user_id,
    created_at::TIMESTAMPTZ AS opened_at, closed_at::TIMESTAMPTZ AS closed_at, merged_at::TIMESTAMPTZ AS merged_at
    FROM {name}_file"""


def window_table(con: duckdb.DuckDBPyConnection, table: str, days: int, cutoff: str) -> tuple:
    """Count PRs that are old enough, the share not merged and the merges that come after the limit.

    A PR stays only when the full window fits before the cutoff. This rule looks at the opening date alone,
    so a recent merged PR is left out just like a recent open one.
    """
    return con.execute(f"""
        SELECT count(*), avg((merged_at IS NULL OR merged_at > opened_at + INTERVAL {days} DAY)::INT),
               count(*) FILTER (merged_at > opened_at + INTERVAL {days} DAY)
        FROM {table} WHERE opened_at + INTERVAL {days} DAY <= TIMESTAMPTZ '{cutoff}+00'""").fetchone()


def markdown(header: list[str], rows: list[tuple]) -> str:
    def cell(value: object) -> str:
        if isinstance(value, float):
            return f"{value:.1%}"
        return f"{value:,}" if isinstance(value, int) else str(value)

    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]) + "\n"


def main() -> None:
    con = connect("pull_request", "all_pull_request", "pr_timeline")
    parts = ["# Data check numbers\n"]

    def add(title: str, header: list[str], sql: str) -> None:
        parts.append(f"## {title}\n\n" + markdown(header, con.execute(sql).fetchall()))

    for name in SOURCES:
        con.execute(LOAD.format(name=name))
    sizes = " UNION ALL ".join(
        f"SELECT '{label}', count(*), count(DISTINCT id), count(DISTINCT repo_id), min(opened_at)::DATE::VARCHAR,"
        f" max(opened_at)::DATE::VARCHAR, max(closed_at)::DATE::VARCHAR FROM {name}" for name, label in SOURCES.items())
    add("Size", ["PRs from", "PRs", "different ids", "repositories", "first opened", "last opened", "last ending"], sizes)

    rows = []
    for name, label in SOURCES.items():
        for days in (14, 30, 60):
            rows.append((label, days, *window_table(con, name, days, DATASET_CUTOFF)))
    parts.append("## Label window\n\n" + markdown(
        ["PRs from", "days", "PRs that stay", "not merged", "merges after the limit"], rows))

    keep = f"opened_at + INTERVAL {LABEL_WINDOW_DAYS} DAY <= TIMESTAMPTZ '{DATASET_CUTOFF}+00'"
    label = f"(merged_at IS NULL OR merged_at > opened_at + INTERVAL {LABEL_WINDOW_DAYS} DAY)"
    for title, column in {"agent": "agent", "month": "strftime(opened_at, '%Y-%m')"}.items():
        add(f"PRs that stay, by {title}", [title, "PRs", "repositories", "not merged"],
            f"SELECT {column}, count(*), count(DISTINCT repo_id), avg({label}::INT) FROM pull_request"
            f" WHERE {keep} GROUP BY 1 ORDER BY 1")
    add("Endings that arrived late, by opening month", ["month", "PRs", "last ending seen", "still open"],
        """SELECT strftime(opened_at, '%Y-%m'), count(*), max(closed_at)::DATE::VARCHAR, avg((closed_at IS NULL)::INT)
           FROM pull_request GROUP BY 1 ORDER BY 1""")
    add("Do commits have a date?", ["event", "events", "with a date"],
        "SELECT event, count(*), count(created_at) FROM pr_timeline_file WHERE event = 'committed' GROUP BY 1")
    add("Title changed after opening", ["agent", "title changed", "PRs", "not merged"], f"""
        WITH renamed AS (SELECT DISTINCT pr_id FROM pr_timeline_file WHERE event = 'renamed')
        SELECT agent, CASE WHEN r.pr_id IS NULL THEN 'no' ELSE 'yes' END, count(*), avg({label}::INT)
        FROM pull_request p LEFT JOIN renamed r ON r.pr_id = p.id WHERE {keep} GROUP BY 1, 2 ORDER BY 1, 2""")

    for name, text in SOURCES.items():
        add(f"Merged within 5 minutes: {text}", ["agent", "merged PRs", "within 5 minutes"],
            f"""SELECT agent, count(*), avg((merged_at <= opened_at + INTERVAL 5 MINUTE)::INT) FROM {name}
            WHERE merged_at IS NOT NULL GROUP BY 1 ORDER BY 1""")
    add("Agents by opening month", ["month", "agent", "share of PRs"], """
        SELECT strftime(opened_at, '%Y-%m'), agent, count(*) / sum(count(*)) OVER (PARTITION BY strftime(opened_at, '%Y-%m'))
        FROM pull_request WHERE opened_at >= '2025-05-01' GROUP BY 1, 2 ORDER BY 1, 3 DESC""")

    out = pathlib.Path("out")
    out.mkdir(exist_ok=True)
    shutil.copy(hf_hub_download(RELEASE, "README.md", repo_type="dataset", revision=REVISION), out / "dataset_card.md")
    (out / "data_check.md").write_text("\n".join(parts))
    print("\n".join(parts))


if __name__ == "__main__":
    main()
