"""How often are the title and the text edited after a PR opens? Asks GitHub about a random sample.

Read-only. Prints totals per agent, no names.
"""
import json
import os
import time
import urllib.request

import duckdb
from huggingface_hub import HfApi, hf_hub_download

RELEASE = "hao-li/AIDev"
PER_AGENT = 400
BATCH = 20
FIELDS = """createdAt bodyText userContentEdits(first: 100) { totalCount nodes { editedAt } }
 timelineItems(itemTypes: [RENAMED_TITLE_EVENT], first: 50) { nodes { ... on RenamedTitleEvent { createdAt } } }
 changedFiles additions deletions"""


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


def main() -> None:
    sha = HfApi().dataset_info(RELEASE).sha
    path = hf_hub_download(RELEASE, "pull_request.parquet", repo_type="dataset", revision=sha)
    con = duckdb.connect()
    rows = con.execute(f"""SELECT id, agent, split_part(repo_url, '/repos/', 2), number, created_at::TIMESTAMPTZ,
        merged_at IS NULL FROM read_parquet('{path}') WHERE created_at < '2026-01-30'
        QUALIFY row_number() OVER (PARTITION BY agent ORDER BY hash(id)) <= {PER_AGENT}""").fetchall()
    con.execute("""CREATE TABLE e(agent VARCHAR, not_merged BOOL, opened TIMESTAMPTZ, edited TIMESTAMPTZ[],
        renamed TIMESTAMPTZ[], total INT)""")
    missing = 0
    for start in range(0, len(rows), BATCH):
        batch = rows[start:start + BATCH]
        parts = [f'p{i}: repository(owner: {json.dumps(r[2].split("/")[0])}, name: {json.dumps(r[2].split("/")[1])})'
                 f' {{ pullRequest(number: {r[3]}) {{ {FIELDS} }} }}' for i, r in enumerate(batch)]
        answer = graphql("query {" + "\n".join(parts) + "}")
        if start == 0 and answer.get("errors"):
            print("first errors", [e.get("type") for e in answer["errors"]][:5], answer["errors"][0].get("message", "")[:200])
        data = answer.get("data") or {}
        for i, r in enumerate(batch):
            pr = (data.get(f"p{i}") or {}).get("pullRequest")
            if not pr:
                missing += 1
                continue
            edits = pr["userContentEdits"] or {"nodes": [], "totalCount": 0}
            con.execute("INSERT INTO e VALUES (?,?,?,?,?,?)", [
                r[1], r[5], pr["createdAt"], [n["editedAt"] for n in edits["nodes"]],
                [n["createdAt"] for n in pr["timelineItems"]["nodes"]], edits["totalCount"]])
    print("asked", len(rows), "missing", missing)
    con.sql("""WITH x AS (SELECT *, len(list_filter(edited, lambda t: t > opened + INTERVAL 1 MINUTE)) > 0 body_edited,
        len(list_filter(renamed, lambda t: t > opened + INTERVAL 1 MINUTE)) > 0 title_edited FROM e)
        SELECT agent, count(*) n, avg(body_edited::INT) body_edited, avg(title_edited::INT) title_edited,
        avg(not_merged::INT) FILTER (body_edited) nm_if_body_edited,
        avg(not_merged::INT) FILTER (NOT body_edited) nm_if_not FROM x GROUP BY 1 ORDER BY 1""").show(max_width=200)


if __name__ == "__main__":
    main()
