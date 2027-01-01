"""Count the PRs of the replay repositories. Shows if a repository moved or stopped. Reads no PR and no ending."""
import json
import time

from pr_triage.opening_text import Budget, ask
from pr_triage.replay_repositories import replay_repositories

BATCH = 10


def main() -> None:
    names, budget, rows = replay_repositories(), Budget(time.time() + 600), []
    for start in range(0, len(names), BATCH):
        parts = []
        for i, name in enumerate(names[start:start + BATCH]):
            owner, short = (json.dumps(part) for part in name.split("/"))
            parts.append(f"r{i}: repository(owner: {owner}, name: {short}) {{ nameWithOwner isArchived }}")
            for key, days in (("h", "2026-02-01..2026-11-02"), ("w", "2026-09-04..2026-11-02")):
                query = json.dumps(f"repo:{name} is:pr created:{days}")
                parts.append(f"{key}{i}: search(type: ISSUE, query: {query}, first: 1) {{ issueCount }}")
        data = (ask("query { rateLimit { cost remaining resetAt } " + " ".join(parts) + " }", budget) or {}).get("data") or {}
        for i, name in enumerate(names[start:start + BATCH]):
            repo = data.get(f"r{i}") or {}
            rows.append((name, repo.get("nameWithOwner"), repo.get("isArchived"),
                         *((data.get(f"{k}{i}") or {}).get("issueCount") for k in "hw")))
    for row in rows:
        moved = (row[1] or "").lower() != row[0]
        print("ROW", row[0], row[3], row[4], "archived" if row[2] else "", ("moved" if row[1] else "not found") if moved else "")
    print("all PRs from February", sum(row[3] or 0 for row in rows), "all PRs in replay 1", sum(row[4] or 0 for row in rows),
          "pages", sum((row[3] or 0) // 100 + 1 for row in rows))


if __name__ == "__main__":
    main()
