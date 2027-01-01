"""Check if GitHub still knows a PR as it was at opening. Read only. Prints shares per agent, no titles or names."""
import json
from collections import Counter
from datetime import datetime, timedelta

from pr_triage.dataset import connect
from pr_triage.edit_check import graphql

PER_AGENT = 200
BATCH = 10
# In a timeline, totalCount counts all events. filteredCount counts only the asked type.
FIELDS = """createdAt title body
 userContentEdits(last: 1) { totalCount nodes { editedAt diff } }
 newest: userContentEdits(first: 1) { nodes { diff } }
 renames: timelineItems(itemTypes: [RENAMED_TITLE_EVENT], first: 1) {
   filteredCount nodes { ... on RenamedTitleEvent { createdAt previousTitle } } }
 pushes: timelineItems(itemTypes: [HEAD_REF_FORCE_PUSHED_EVENT], first: 1) { filteredCount }
 commits(first: 50) { totalCount nodes { commit { committedDate additions deletions } } }"""


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text)


def opening_title(pr: dict) -> str | None:
    renames = pr["renames"]
    return renames["nodes"][0].get("previousTitle") if renames["filteredCount"] else pr["title"]


def opening_text(pr: dict) -> str | None:
    """The API lists the newest edit first, so the last entry is the oldest version."""
    edits = pr["userContentEdits"]
    if edits is None:  # no answer is not the same as no edit
        return None
    if not edits["totalCount"]:
        return pr["body"]
    if not any(edits["nodes"] or []):  # GitHub sometimes returns an empty entry
        return None
    oldest = edits["nodes"][-1]
    if moment(oldest["editedAt"]) <= moment(pr["createdAt"]) + timedelta(minutes=1):
        return oldest["diff"]
    return None


def opening_lines(pr: dict) -> int | None:
    """Estimate the changed lines at opening from the commits that are dated before it.

    The date belongs to the commit, not to the push, so this is not exact. None when it cannot be known.
    """
    commits = pr["commits"]
    if pr["pushes"]["filteredCount"] or commits["totalCount"] > len(commits["nodes"]):
        return None
    if not all(c and c["commit"] for c in commits["nodes"]):  # a partial answer
        return None
    early = [c["commit"] for c in commits["nodes"] if moment(c["commit"]["committedDate"]) <= moment(pr["createdAt"])]
    return sum(c["additions"] + c["deletions"] for c in early) if early else None


def same_text(stored: str | None, current: str | None) -> bool:
    """True when the edit history stores the full text. Line endings and outer spaces do not count."""
    return " ".join((stored or "").split()) == " ".join((current or "").split())


def main() -> None:
    con = connect("pull_request")
    rows = con.execute(f"""SELECT agent, split_part(repo_url, '/repos/', 2), number,
        merged_at IS NULL OR merged_at::TIMESTAMPTZ > created_at::TIMESTAMPTZ + INTERVAL 60 DAY
        FROM pull_request_file WHERE created_at::TIMESTAMPTZ <= TIMESTAMPTZ '2026-01-31 00:00+00'
        QUALIFY row_number() OVER (PARTITION BY agent ORDER BY hash(id + 1)) <= {PER_AGENT}""").fetchall()
    con.execute("""CREATE TABLE answers(agent VARCHAR, not_merged BOOL, title BOOL, body BOOL, lines BOOL, no_lines BOOL, renamed BOOL)""")
    problems: Counter = Counter()
    cost = 0
    full_text: Counter = Counter()
    missing: Counter = Counter()
    for start in range(0, len(rows), BATCH):
        batch = rows[start:start + BATCH]
        parts = ["rateLimit { cost remaining }"]
        for i, (_, repo, number, _) in enumerate(batch):
            owner, name = (json.dumps(part) for part in repo.split("/"))
            parts.append(f"p{i}: repository(owner: {owner}, name: {name}) "
                         f"{{ pullRequest(number: {number}) {{ {FIELDS} }} }}")
        answer = graphql("query {" + "\n".join(parts) + "}")
        problems.update(e.get("type", "UNKNOWN") for e in answer.get("errors", []))
        data = answer.get("data") or {}
        cost += (data.get("rateLimit") or {}).get("cost", 0)
        for i, (agent, _, _, not_merged) in enumerate(batch):
            pr = (data.get(f"p{i}") or {}).get("pullRequest")
            if not pr:
                problems["pull requests without an answer"] += 1
                missing[not_merged] += 1
                continue
            newest = [n for n in (pr["newest"] or {"nodes": []})["nodes"] if n]
            if newest:
                full_text[same_text(newest[0]["diff"], pr["body"])] += 1
            con.execute("INSERT INTO answers VALUES (?,?,?,?,?,?,?)", [
                agent, not_merged, opening_title(pr) is not None, opening_text(pr) is not None,
                opening_lines(pr) is not None, opening_lines(pr) == 0,
                pr["renames"]["filteredCount"] > 0])
    print("asked", len(rows), dict(problems), "API cost", cost)
    print("edited PRs where the newest stored version equals the current text:", dict(full_text))
    print("without an answer, by not merged:", dict(missing))
    con.sql("""SELECT count(*) n, count(*) FILTER (renamed) renamed, count(*) FILTER (no_lines) zero_lines,
        count(*) FILTER (lines) lines_known FROM answers""").show()
    for part in ("title", "body", "lines"):
        print(f"\n{part}: share with a known first version")
        con.sql(f"""SELECT agent, count(*) n, round(avg({part}::INT), 3) known,
            round(avg(not_merged::INT) FILTER ({part}), 3) not_merged_if_known,
            round(avg(not_merged::INT) FILTER (NOT {part}), 3) not_merged_if_unknown
            FROM answers GROUP BY ROLLUP(agent) ORDER BY agent NULLS LAST""").show(max_width=200)


if __name__ == "__main__":
    main()
