"""Collect the agent PRs of the replay repositories from the GitHub API. Read only. The plan is in docs/specs/4b-replay-test.md.

python -m pr_triage.replay_collect 1   the PRs for replay 1 and the history before them

It uses the search queries of the AIDev authors. The log shows counts only. It never shows how the PRs of the replay ended.
"""
import json
import pathlib
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import duckdb

from pr_triage.dataset import connect
from pr_triage.opening_state import moment
from pr_triage.opening_text import Budget, ask, opening_state
from pr_triage.replay_repositories import replay_repositories
from pr_triage.settings import LABEL_WINDOW_DAYS, ROOT

# The first opening day and the first day after the last opening day, in UTC.
REPLAYS = {"1": ("2026-09-04", "2026-11-03"), "2": ("2026-11-03", "2026-12-06")}
HISTORY_START = "2026-02-01"  # the dataset ends on March 31. Two months are read twice to compare the two sources
LOCKED = ROOT / "models" / "replay_model.json.gz"
PAGE = 50
MOST = 900  # GitHub shows at most 1,000 results for a search
THREADS = 4
CLAUDE_TEXT = re.compile(r"co-authored-by\W+claude\b|generated with\W+claude code", re.IGNORECASE)
# The queries of the AIDev dataset card. The names are the values of its field "agent".
QUERIES = [
    ("Copilot", "head:copilot/"), ("OpenAI_Codex", "head:codex/"), ("Cursor", "head:cursor/"),
    ("Google_Jules", "author:app/google-labs-jules"), ("Devin", "author:app/devin-ai-integration"),
    ("Claude_Code", "author:app/claude"), ("Claude_Code", '"Co-Authored-By: Claude" in:body'),
    ("Claude_Code", '"Generated with Claude Code" in:body'),
]
BRANCHES = {"OpenAI_Codex": "codex/", "Cursor": "cursor/", "Copilot": "copilot/"}
BOTS = {"copilot-swe-agent": "Copilot", "copilot": "Copilot", "google-labs-jules": "Google_Jules",
        "devin-ai-integration": "Devin", "claude": "Claude_Code"}
FIELDS = """fullDatabaseId number createdAt closedAt mergedAt state title body isDraft headRefName
 repository { databaseId }
 author { __typename login ... on User { databaseId createdAt } ... on Bot { databaseId } }
 userContentEdits(last: 1) { totalCount nodes { editedAt diff } }
 events: timelineItems(itemTypes: [RENAMED_TITLE_EVENT, READY_FOR_REVIEW_EVENT, CONVERT_TO_DRAFT_EVENT], first: 20) {
   filteredCount nodes { __typename ... on RenamedTitleEvent { previousTitle } } }"""
LIMIT = "rateLimit { cost remaining resetAt }"
COLUMNS = {
    "id": "BIGINT", "number": "BIGINT", "agent": "VARCHAR", "user_id": "BIGINT", "user": "VARCHAR", "state": "VARCHAR",
    "created_at": "VARCHAR", "closed_at": "VARCHAR", "merged_at": "VARCHAR", "repo_id": "BIGINT", "repo_url": "VARCHAR",
    "account_created_at": "VARCHAR", "agent_at_opening": "VARCHAR", "first_title": "VARCHAR", "first_body": "VARCHAR",
    "first_draft": "BOOLEAN", "read_at": "VARCHAR"}

ENDINGS = {"id": "BIGINT", "closed_at": "VARCHAR", "merged_at": "VARCHAR"}


def agent_of(pr: dict, body: str | None) -> str | None:
    """The rules of the dataset. A bot account or a branch counts more than a line in the text."""
    author = pr["author"] or {}
    bot = BOTS.get(author.get("login", "").lower()) if author.get("__typename") == "Bot" else None
    if bot in ("Copilot", "Google_Jules", "Devin"):
        return bot if bot != "Copilot" or pr["headRefName"].startswith(BRANCHES["Copilot"]) else None
    for agent in ("OpenAI_Codex", "Cursor"):
        if pr["headRefName"].startswith(BRANCHES[agent]):
            return agent
    return "Claude_Code" if bot or CLAUDE_TEXT.search(body or "") else None


def login_of(pr: dict) -> str:
    """The dataset has the names of the REST API: a bot ends with [bot], only Copilot does not."""
    author = pr["author"] or {"login": "ghost", "__typename": "User"}
    if author["__typename"] != "Bot":
        return author["login"]
    return "Copilot" if BOTS.get(author["login"].lower()) == "Copilot" else f"{author['login']}[bot]"


def to_row(pr: dict, repo: "Repository", read_at: str) -> tuple | None:
    agent = agent_of(pr, pr["body"])
    if agent is None:
        return None
    title, body, draft = opening_state(pr)
    known = title is not None and body is not None and draft is not None
    author = pr["author"] or {}
    return (int(pr["fullDatabaseId"]), pr["number"], agent, author.get("databaseId"), login_of(pr),
            "open" if pr["state"] == "OPEN" else "closed", pr["createdAt"], pr["closedAt"], pr["mergedAt"], repo.repo_id,
            f"https://api.github.com/repos/{repo.name}", author.get("createdAt"), agent_of(pr, body) if known else None,
            title if known else None, body if known else None, draft if known else None, read_at)


@dataclass
class Repository:
    listed: str  # the name in the approved list
    name: str  # the name today
    repo_id: int


@dataclass
class Result:
    rows: dict[int, tuple] = field(default_factory=dict)
    counts: Counter = field(default_factory=Counter)
    missing: Counter = field(default_factory=Counter)  # by repository
    lock: threading.Lock = field(default_factory=threading.Lock)


def find_repositories(names: list[str], known: dict[str, int], budget: Budget) -> tuple[list[Repository], Counter]:
    found, counts = [], Counter()
    for start in range(0, len(names), 50):
        part = names[start:start + 50]
        fields = []
        for i, name in enumerate(part):
            owner, short = (json.dumps(piece) for piece in name.split("/"))
            fields.append(f"r{i}: repository(owner: {owner}, name: {short}) {{ databaseId nameWithOwner isArchived }}")
        data = ask_or_stop(f"query {{ {LIMIT} {' '.join(fields)} }}", budget, may_be_gone=True)
        for i, name in enumerate(part):
            repo = data.get(f"r{i}")
            if repo is None:
                counts["not found"] += 1
                continue
            if repo["databaseId"] != known.get(name):  # another repository has the old name now
                counts["another repository"] += 1
                continue
            counts["archived"] += repo["isArchived"]
            counts["moved"] += repo["nameWithOwner"].lower() != name
            found.append(Repository(name, repo["nameWithOwner"], repo["databaseId"]))
    return found, counts


def search_text(repo: Repository, rule: str, start: datetime, end: datetime) -> str:
    """GitHub counts both ends of a range, so the range stops one second before the end."""
    last = end - timedelta(seconds=1)
    return f"repo:{repo.name} is:pr {rule} created:{start:%Y-%m-%dT%H:%M:%SZ}..{last:%Y-%m-%dT%H:%M:%SZ} sort:created-asc"


def ask_or_stop(query: str, budget: Budget, may_be_gone: bool = False) -> dict:
    """An answer with a hole would lose PRs without a trace, so the run stops. Large pages can be too much work.

    may_be_gone: GitHub may say NOT_FOUND. Every other problem is asked again.
    """
    for attempt in range(6):
        answer = ask(query.replace(f"first: {PAGE},", "first: 10,") if attempt > 1 else query, budget) or {}
        data, errors = answer.get("data"), answer.get("errors") or []
        gone = {e["path"][0] for e in errors if may_be_gone and e.get("type") == "NOT_FOUND" and e.get("path")}
        if data and len(gone) == len(errors) and all(v is not None or k in gone for k, v in data.items()):
            return data
        time.sleep(30 * attempt)  # also long enough for the limits that GitHub does not explain
    raise SystemExit("Stop: GitHub gave no complete answer.")


def count(searches: list[str], budget: Budget) -> list[int]:
    numbers = []
    for start in range(0, len(searches), 20):
        parts = [f"s{i}: search(type: ISSUE, query: {json.dumps(text)}, first: 1) {{ issueCount }}"
                 for i, text in enumerate(searches[start:start + 20])]
        data = ask_or_stop(f"query {{ {LIMIT} {' '.join(parts)} }}", budget)
        numbers += [data[f"s{i}"]["issueCount"] for i in range(len(parts))]
    return numbers


def windows(repo: Repository, rule: str, start: datetime, end: datetime, number: int, budget: Budget) -> list[tuple]:
    """Split the time until each part has few enough results."""
    if not number:
        return []
    if number <= MOST or end - start <= timedelta(hours=1):
        return [(repo, rule, start, end, number)]
    middle = (start + (end - start) / 2).replace(microsecond=0)
    halves = [(start, middle), (middle, end)]
    numbers = count([search_text(repo, rule, *half) for half in halves], budget)
    return [w for half, n in zip(halves, numbers, strict=True) for w in windows(repo, rule, *half, n, budget)]


def read_pages(search: str, budget: Budget) -> dict[str, dict]:
    """All PRs of one search by id. An empty entry means that GitHub did not give the PR."""
    found, cursor = {}, ""
    while True:
        data = ask_or_stop(f"query {{ {LIMIT} found: search(type: ISSUE, query: {json.dumps(search)}, "
                           f"first: {PAGE},{cursor}) {{ pageInfo {{ hasNextPage endCursor }} nodes {{ ... on PullRequest "
                           f"{{ {FIELDS} }} }} }} }}", budget)
        found |= {pr["fullDatabaseId"]: pr for pr in data["found"]["nodes"] if pr}
        page = data["found"]["pageInfo"]
        if not page["hasNextPage"]:
            return found
        cursor = f" after: {json.dumps(page['endCursor'])}"


def read_window(window: tuple, budget: Budget, result: Result) -> None:
    repo, rule, start, end, number = window
    found: dict[str, dict] = {}
    for _ in range(3):
        found |= read_pages(search_text(repo, rule, start, end), budget)
        if len(found) >= number:
            break
    read_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with result.lock:
        result.counts["search results"] += len(found)
        result.missing[repo.repo_id] += max(0, number - len(found))
        for pr in found.values():
            row = to_row(pr, repo, read_at)
            if pr["repository"]["databaseId"] != repo.repo_id:
                result.counts["in another repository"] += 1
            elif row is None:
                result.counts[f"not by the rules: {rule}"] += 1
            else:
                result.rows[row[0]] = row


def too_many_missing(result: Result) -> bool:
    """Look at all repositories together and at each one."""
    size = Counter(row[9] for row in result.rows.values())
    return (sum(result.missing.values()) > 0.005 * result.counts["search results"]
            or any(n > 5 and n > 0.02 * size[repo] for repo, n in result.missing.items()))


def collect(repositories: list[Repository], start: datetime, end: datetime, budget: Budget) -> Result:
    result = Result()
    tasks = [(repo, rule, start, end) for repo in repositories for _, rule in QUERIES]
    numbers = count([search_text(*task) for task in tasks], budget)
    print(f"{sum(numbers):,} search results in {sum(n > 0 for n in numbers):,} searches", flush=True)
    parts = [w for task, n in zip(tasks, numbers, strict=True) for w in windows(*task, n, budget)]
    with ThreadPoolExecutor(THREADS) as pool:
        for i, _ in enumerate(pool.map(lambda w: read_window(w, budget, result), parts), 1):
            if i % 50 == 0 or i == len(parts):
                print(f"{i} of {len(parts)} parts, {len(result.rows):,} PRs, {budget.cost} points", flush=True)
    return result


def later_endings(con: duckdb.DuckDBPyConnection, repositories: list[Repository], found: set[tuple],
                  budget: Budget) -> list[tuple]:
    """Some PRs of the dataset were open on its last day and are not in our search. Read how they ended."""
    names = {repo.repo_id: repo.name for repo in repositories}
    rows = con.execute("""SELECT id, repo_id::BIGINT, "number", created_at FROM pull_request_file
        WHERE closed_at IS NULL AND merged_at IS NULL
            AND repo_id::BIGINT IN (SELECT unnest(?)) ORDER BY id""", [list(names)]).fetchall()
    rows = [row for row in rows if (row[1], row[2]) not in found]  # the dataset has other ids
    endings, lost = [], 0
    for start in range(0, len(rows), PAGE):
        part = rows[start:start + PAGE]
        fields = []
        for i, (_, repo_id, number, _) in enumerate(part):
            owner, short = (json.dumps(piece) for piece in names[repo_id].split("/"))
            fields.append(f"p{i}: repository(owner: {owner}, name: {short}) {{ "
                          f"pullRequest(number: {number}) {{ createdAt closedAt mergedAt }} }}")
        data = ask_or_stop(f"query {{ {LIMIT} {' '.join(fields)} }}", budget, may_be_gone=True)
        for i, (pr_id, _, _, opened) in enumerate(part):
            pr = (data.get(f"p{i}") or {}).get("pullRequest")
            if pr and moment(pr["createdAt"]) == moment(opened):
                endings.append((pr_id, pr["closedAt"], pr["mergedAt"]))
            else:
                lost += 1
    print(f"older PRs without an ending in the dataset: {len(rows):,}, not found now: {lost:,}, "
          f"ended since then: {sum(row[1] is not None for row in endings):,}")
    return endings


def compare_sources(con: duckdb.DuckDBPyConnection, target: str, repositories: list[Repository]) -> None:
    """February and March 2026 are in both sources. Show how well they agree."""
    con.execute("CREATE TEMP TABLE repos AS SELECT unnest(?) repo_id", [[repo.repo_id for repo in repositories]])
    rows = con.execute(f"""SELECT coalesce(a.agent, 'none') dataset, coalesce(b.agent, 'none') ours, count(*),
            count(*) FILTER (a.created_at::TIMESTAMPTZ <> b.created_at::TIMESTAMPTZ)
        FROM (SELECT * FROM pull_request_file WHERE created_at >= '{HISTORY_START}' AND repo_id::BIGINT IN (FROM repos)) a
        FULL JOIN (SELECT * FROM read_parquet('{target}') WHERE created_at < '2026-04-01') b
            ON a.repo_id::BIGINT = b.repo_id AND a."number" = b."number"
        GROUP BY ALL ORDER BY 3 DESC""").fetchall()
    for dataset, ours, number, other_time in rows:
        print("OVERLAP dataset", dataset, "| ours", ours, "|", number, "| other opening time", other_time)


def save(rows: list[tuple], target: str, columns: dict[str, str]) -> None:
    with duckdb.connect() as con:
        con.execute("CREATE TABLE t(" + ", ".join(f'"{name}" {kind}' for name, kind in columns.items()) + ")")
        if rows:
            con.executemany(f"INSERT INTO t VALUES ({', '.join('?' * len(columns))})", rows)
        con.execute(f"COPY t TO '{target}' (FORMAT parquet, COMPRESSION zstd)")


def may_start(replay: str, now: datetime) -> str | None:
    """The reason not to start. The model must be locked and every PR of the replay must have its full 60 days."""
    if not LOCKED.exists():
        return "the model is not locked yet"
    ready = datetime.fromisoformat(REPLAYS[replay][1]).replace(tzinfo=UTC) + timedelta(days=LABEL_WINDOW_DAYS)
    return None if now >= ready else f"the last PRs need time until {ready:%Y-%m-%d}"


def dataset_cutoff(replay: str) -> str:
    """The moment when the last PR of the replay has its full 60 days."""
    return f"{datetime.fromisoformat(REPLAYS[replay][1]) + timedelta(days=LABEL_WINDOW_DAYS):%Y-%m-%d %H:%M:%S}"


def gather(folder: pathlib.Path, end: datetime) -> None:
    """Read the agent PRs of the repositories until `end` and save them."""
    budget = Budget(time.time() + 300 * 60)
    con = connect("pull_request", "repository")
    known = dict(con.execute("SELECT lower(full_name), id FROM repository_file").fetchall())
    repositories, counts = find_repositories(replay_repositories(), known, budget)
    print("repositories:", len(repositories), dict(counts))
    result = collect(repositories, datetime.fromisoformat(HISTORY_START).replace(tzinfo=UTC), end, budget)
    print("counts:", dict(result.counts), "missing:", sum(result.missing.values()))
    if too_many_missing(result):
        raise SystemExit("Stop: too many search results are missing.")
    folder.mkdir(parents=True, exist_ok=True)
    rows = sorted(result.rows.values())
    save(rows, str(folder / "prs.parquet"), COLUMNS)
    (folder / "repositories.json").write_text(json.dumps([vars(r) for r in repositories]))
    months = Counter((row[6][:7], row[2]) for row in rows)
    for (month, agent), number in sorted(months.items()):
        print("ROW", month, agent, number)
    compare_sources(con, str(folder / "prs.parquet"), repositories)
    save(later_endings(con, repositories, {(row[9], row[1]) for row in rows}, budget), str(folder / "endings.parquet"), ENDINGS)
    print(f"{len(rows):,} PRs, {budget.cost} points")


def main() -> None:
    replay = sys.argv[1]
    if "--cutoff" in sys.argv:
        print(dataset_cutoff(replay))
        return
    problem = may_start(replay, datetime.now(UTC))
    if problem:
        raise SystemExit(f"Stop: {problem}.")
    gather(ROOT / "data" / "replay" / replay, datetime.fromisoformat(REPLAYS[replay][1]).replace(tzinfo=UTC))


if __name__ == "__main__":
    main()
