"""How often are the title and the text edited after a PR opens? Asks GitHub about a random sample.

Read-only. Prints totals per agent, no names.
"""
import json
import os
import time
import urllib.request
from collections import Counter
from datetime import datetime, timedelta

from pr_triage.dataset import connect

PER_AGENT = 400
BATCH = 20
FIELDS = """createdAt userContentEdits(first: 100) { totalCount nodes { editedAt } }
 timelineItems(itemTypes: [RENAMED_TITLE_EVENT], first: 50) { nodes { ... on RenamedTitleEvent { createdAt } } }"""


def graphql(query: str) -> dict:
    request = urllib.request.Request(
        "https://api.github.com/graphql", json.dumps({"query": query}).encode(),
        {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Content-Type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except OSError as error:
            print("retry", attempt, str(error)[:100])
            time.sleep(10 * (attempt + 1))
    return {}


def changed_later(opened: str, moments: list[str]) -> bool:
    """A change counts when it comes more than one minute after opening. ISO dates from GitHub, in UTC."""
    limit = datetime.fromisoformat(opened) + timedelta(minutes=1)
    return any(datetime.fromisoformat(moment) > limit for moment in moments)


def main() -> None:
    con = connect("pull_request")
    rows = con.execute(f"""SELECT id, agent, split_part(repo_url, '/repos/', 2), number, created_at::TIMESTAMPTZ,
        merged_at IS NULL FROM pull_request_file WHERE created_at < '2026-01-30'
        QUALIFY row_number() OVER (PARTITION BY agent ORDER BY hash(id)) <= {PER_AGENT}""").fetchall()
    con.execute("CREATE TABLE answers(agent VARCHAR, not_merged BOOL, text_changed BOOL, title_changed BOOL)")
    problems: Counter = Counter()
    for start in range(0, len(rows), BATCH):
        batch = rows[start:start + BATCH]
        parts = []
        for i, (_, _, repo, number, _, _) in enumerate(batch):
            owner, name = (json.dumps(part) for part in repo.split("/"))
            parts.append(f"p{i}: repository(owner: {owner}, name: {name}) "
                         f"{{ pullRequest(number: {number}) {{ {FIELDS} }} }}")
        answer = graphql("query {" + "\n".join(parts) + "}")
        # Print the type only. The message can hold the name of a repository owner.
        problems.update(e.get("type", "UNKNOWN") for e in answer.get("errors", []))
        data = answer.get("data") or {}
        for i, (_, agent, _, _, _, not_merged) in enumerate(batch):
            pr = (data.get(f"p{i}") or {}).get("pullRequest")
            if not pr:
                problems["pull requests without an answer"] += 1
                continue
            edits = (pr["userContentEdits"] or {"nodes": []})["nodes"]
            con.execute("INSERT INTO answers VALUES (?,?,?,?)", [
                agent, not_merged, changed_later(pr["createdAt"], [n["editedAt"] for n in edits]),
                changed_later(pr["createdAt"], [n["createdAt"] for n in pr["timelineItems"]["nodes"]])])
    print("asked", len(rows), dict(problems))
    con.sql("""SELECT agent, count(*) n, round(avg(text_changed::INT), 4) text_changed,
        round(avg(title_changed::INT), 4) title_changed,
        round(avg(not_merged::INT) FILTER (text_changed), 4) not_merged_if_changed,
        round(avg(not_merged::INT) FILTER (NOT text_changed), 4) not_merged_if_same
        FROM answers GROUP BY 1 ORDER BY 1""").show(max_width=200)


if __name__ == "__main__":
    main()
