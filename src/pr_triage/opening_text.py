"""Collect the title, the text and the draft state of old PRs as they were at opening. Read only.

The plan is in docs/specs/3b-model-upgrade.md. The log shows counts only, because titles and texts can hold names.
"""
import argparse
import http.client
import json
import os
import pathlib
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

import duckdb

from pr_triage.dataset import connect
from pr_triage.opening_state import moment, opening_text
from pr_triage.settings import ROOT

FOLDER = ROOT / "data" / "opening"
BATCH = 50
PER_FILE = 2000
THREADS = 4
RESERVE = 30  # points that stay unused in each hour
DRAFT_BEFORE = {"ReadyForReviewEvent": True, "ConvertToDraftEvent": False}
# GitHub counts 1 point for 100 connections. Two connections for each PR make 50 PRs cost 1 point.
FIELDS = """createdAt title body isDraft
 userContentEdits(last: 1) { totalCount nodes { editedAt diff } }
 events: timelineItems(itemTypes: [RENAMED_TITLE_EVENT, READY_FOR_REVIEW_EVENT, CONVERT_TO_DRAFT_EVENT], first: 20) {
   filteredCount nodes { __typename ... on RenamedTitleEvent { previousTitle } } }"""
PERIODS = {
    "choose": "opened < '2025-08-02' OR (opened >= '2025-10-01' AND opened < '2025-11-02')",
    "rest": "(opened >= '2025-08-02' AND opened < '2025-10-01') OR (opened >= '2026-01-01' AND opened < '2026-01-31')",
    "late2025": "opened >= '2025-11-02' AND opened < '2026-01-01'",
}


def first_event(pr: dict, kinds: set[str]) -> tuple[bool, dict | None]:
    """Return if the answer is certain. Also return the first event of these kinds. GitHub lists the oldest event first."""
    events = pr["events"]
    nodes = (events or {}).get("nodes")
    if nodes is None:
        return False, None
    for event in nodes:
        if not event:  # an empty entry can hide the event that we look for
            return False, None
        if event["__typename"] in kinds:
            return True, event
    return events["filteredCount"] <= len(nodes), None


def opening_state(pr: dict) -> tuple[str | None, str | None, bool | None]:
    certain, rename = first_event(pr, {"RenamedTitleEvent"})
    title = (rename.get("previousTitle") if rename else pr["title"]) if certain else None
    certain, change = first_event(pr, set(DRAFT_BEFORE))
    draft = (DRAFT_BEFORE[change["__typename"]] if change else pr["isDraft"]) if certain else None
    return title, opening_text(pr), draft


def read_answer(row: tuple, pr: dict | None, error: str | None) -> tuple:
    """One output row: id, status, title, text, draft. Only the status "found" has the other values."""
    pr_id, _, _, opened = row
    # A partial answer comes with an error. It must be asked again, or a short problem would remove the PR for good.
    if not pr or error:
        return pr_id, "not found" if error == "NOT_FOUND" else "no answer", None, None, None
    if moment(pr["createdAt"]) != moment(opened):
        return pr_id, "other PR", None, None, None
    title, text, draft = opening_state(pr)
    if title is None or text is None or draft is None:
        return pr_id, "unknown", None, None, None
    return pr_id, "found", title, text, draft


class Budget:
    """All threads stop until the next hour when the points are used."""

    def __init__(self, stop_at: float):
        self.stop_at, self.lock, self.wait_until, self.cost = stop_at, threading.Lock(), 0.0, 0

    def wait(self) -> bool:
        """False when the run has no time left."""
        while True:
            with self.lock:
                until = self.wait_until
            now = time.time()
            if max(now, until) > self.stop_at:
                return False
            if now >= until:
                return True
            time.sleep(min(until - now, 30))

    def pause(self, until: float) -> None:
        with self.lock:
            self.wait_until = max(self.wait_until, until)

    def spent(self, limit: dict | None) -> None:
        if limit:
            with self.lock:
                self.cost += limit["cost"]
            if limit["remaining"] < RESERVE:
                self.pause(moment(limit["resetAt"]).timestamp() + 5)


def ask(query: str, budget: Budget) -> dict | None:
    """Send one query. None means no usable answer, for example a timeout."""
    request = urllib.request.Request(
        "https://api.github.com/graphql", json.dumps({"query": query}).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Content-Type": "application/json"})
    for attempt in range(3):
        if not budget.wait():
            return None
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code in (403, 429):
                budget.pause(time.time() + int(error.headers.get("Retry-After") or 60))
                continue
            if error.code == 401:
                raise SystemExit("Stop: GitHub does not accept the token.") from None
            time.sleep(5)
            return None  # 502 and 504: too much work in one query
        except (OSError, ValueError, http.client.HTTPException):
            time.sleep(5 * (attempt + 1))
            continue
        if any(e.get("type") in ("RATE_LIMITED", "RATE_LIMIT") for e in answer.get("errors", [])):
            budget.pause(time.time() + 300)
            continue
        budget.spent((answer.get("data") or {}).get("rateLimit"))
        return answer
    return None


def read_batch(rows: list[tuple], budget: Budget) -> list[tuple]:
    """Ask for many PRs at once. PRs without an answer are asked again in smaller groups."""
    parts = ["rateLimit { cost remaining resetAt }"]
    for i, (_, repo, number, _) in enumerate(rows):
        owner, name = (json.dumps(part) for part in repo.split("/"))
        parts.append(f"p{i}: repository(owner: {owner}, name: {name}) {{ pullRequest(number: {number}) {{ {FIELDS} }} }}")
    answer = ask("query {" + "\n".join(parts) + "}", budget) or {}
    data = answer.get("data") or {}
    errors = {e["path"][0]: e.get("type") for e in answer.get("errors", []) if e.get("path")}
    result, again = [], []
    for i, row in enumerate(rows):
        pr = (data.get(f"p{i}") or {}).get("pullRequest")
        done = read_answer(row, pr, errors.get(f"p{i}"))
        if done[1] == "no answer" and len(rows) > 1:
            again.append(row)
        else:
            result.append(done)
    step = max(1, len(rows) // 5)
    for start in range(0, len(again), step):
        result += read_batch(again[start:start + step], budget)
    return result


def save(folder: pathlib.Path, rows: list[tuple]) -> None:
    """Write one file. The name changes only when the file is complete."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"part-{time.time_ns()}.parquet"
    with duckdb.connect() as con:
        con.execute("CREATE TABLE t(pr_id BIGINT, status VARCHAR, title VARCHAR, body VARCHAR, is_draft BOOLEAN)")
        con.executemany("INSERT INTO t VALUES (?,?,?,?,?)", rows)
        con.execute(f"COPY t TO '{target}.new' (FORMAT parquet, COMPRESSION zstd)")
    os.rename(f"{target}.new", target)


def known_ids(folder: pathlib.Path) -> set[int]:
    if not any(folder.glob("part-*.parquet")):
        return set()
    return {row[0] for row in duckdb.sql(f"SELECT pr_id FROM '{folder}/part-*.parquet'").fetchall()}


def collect(rows: list[tuple], folder: pathlib.Path, budget: Budget) -> Counter:
    """Ask for all rows that are not in the folder. Rows without an answer are not saved, so the next run asks again."""
    known = known_ids(folder)
    rows = [row for row in rows if row[0] not in known]
    print(f"{len(known):,} known before, {len(rows):,} to ask", flush=True)
    counts: Counter = Counter()
    for start in range(0, len(rows), PER_FILE):
        group = rows[start:start + PER_FILE]
        batches = [group[i:i + BATCH] for i in range(0, len(group), BATCH)]
        ready = []
        with ThreadPoolExecutor(THREADS) as pool:
            for job in as_completed([pool.submit(read_batch, batch, budget) for batch in batches]):
                ready += job.result()
        counts.update(row[1] for row in ready)
        ready = [row for row in ready if row[1] != "no answer"]
        if ready:
            save(folder, ready)
        print(f"{start + len(group):,} asked, {budget.cost} points, {dict(counts)}", flush=True)
        if time.time() > budget.stop_at:
            print("Stop: no time left. The next run continues.")
            break
    return counts


def report(con: duckdb.DuckDBPyConnection, folder: pathlib.Path) -> None:
    """Counts only. Shows no ending of PRs opened after November 1, 2025: later months test or check a model."""
    if not known_ids(folder):
        return
    con.sql(f"""SELECT strftime(opened, '%Y-%m') opened_month, count(*) asked, count(*) FILTER (status = 'found') found,
        round(avg((status = 'found')::INT), 4) share_found,
        count(*) FILTER (status = 'not found') not_found, count(*) FILTER (status = 'other PR') other_pr,
        count(*) FILTER (status = 'unknown') unknown,
        round(avg(not_merged::INT) FILTER (status = 'found'), 3) not_merged_found,
        round(avg(not_merged::INT) FILTER (status <> 'found'), 3) not_merged_others
        FROM wanted JOIN '{folder}/part-*.parquet' USING (pr_id) GROUP BY ROLLUP(1) ORDER BY 1 NULLS LAST""").show(max_width=200)
    con.sql(f"""SELECT agent, count(*) found, round(avg(is_draft::INT), 3) draft, round(median(length(title))) title_length,
        round(median(length(body))) text_length, round(avg((body = '')::INT), 3) no_text,
        round(avg(not_merged::INT) FILTER (is_draft), 3) not_merged_draft,
        round(avg(not_merged::INT) FILTER (NOT is_draft), 3) not_merged_not_draft
        FROM wanted JOIN '{folder}/part-*.parquet' USING (pr_id) WHERE status = 'found'
        GROUP BY ROLLUP(1) ORDER BY 1 NULLS LAST""").show(max_width=200)


def prepare(con: duckdb.DuckDBPyConnection, source: str) -> None:
    con.execute(f"""CREATE TABLE wanted AS SELECT id::BIGINT pr_id, split_part(repo_url, '/repos/', 2) repo,
        "number" pr_number, created_at, agent, (created_at::TIMESTAMPTZ)::TIMESTAMP opened,
        CASE WHEN created_at < '2025-11-02'
            THEN merged_at IS NULL OR merged_at::TIMESTAMPTZ > created_at::TIMESTAMPTZ + INTERVAL 60 DAY END not_merged
        FROM {source}""")


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("period", choices=PERIODS)
    options.add_argument("--limit", type=int, default=10**9)
    options.add_argument("--minutes", type=float, default=330)
    options.add_argument("--folder", type=pathlib.Path, default=FOLDER)
    options = options.parse_args()
    con = connect("pull_request")
    prepare(con, "pull_request_file")
    rows = con.execute(f"""SELECT pr_id, repo, pr_number, created_at FROM wanted WHERE {PERIODS[options.period]}
        ORDER BY hash(pr_id) LIMIT {options.limit}""").fetchall()
    counts = collect(rows, options.folder, Budget(time.time() + options.minutes * 60))
    print("result", dict(counts))
    report(con, options.folder)


if __name__ == "__main__":
    main()
