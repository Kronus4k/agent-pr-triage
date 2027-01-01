"""Propose repositories to follow live. The rules are in docs/specs/4a-live-repositories.md. Prints no person."""
from pr_triage.dataset import connect

QUERY = """
WITH prs AS (
    SELECT repo_id::BIGINT repo_id, user_id, lower("user") login, created_at::TIMESTAMPTZ opened, agent
    FROM pull_request_file
), repos AS (
    SELECT repo_id, count(*) FILTER (opened >= '2026-02-01') recent, count(*) prs, min(opened) first_opened,
        count(DISTINCT user_id) openers, list(DISTINCT login) logins, mode(agent) main_agent
    FROM prs GROUP BY repo_id
), passed AS (
    SELECT r.full_name, r."language" main_language, recent, prs, openers, main_agent,
        row_number() OVER (PARTITION BY lower(split_part(r.full_name, '/', 1)) ORDER BY md5('live-1' || r.full_name)) place
    FROM repos JOIN repository_file r ON r.id = repo_id
    WHERE recent BETWEEN 20 AND 600 AND first_opened < '2026-01-01' AND openers >= 3
        AND NOT list_contains(logins, lower(split_part(r.full_name, '/', 1)))
)
SELECT *, count(*) OVER () passed FROM passed WHERE place <= 2 ORDER BY md5('live-2' || full_name) LIMIT 100
"""


def main() -> None:
    rows = connect("pull_request", "repository").execute(QUERY).fetchall()
    print("passed", rows[0][-1], "agent PRs in two months", sum(row[2] for row in rows))
    for name, language, recent, prs, openers, agent, *_ in sorted(rows, key=lambda row: row[0].lower()):
        print(f"ROW {name},{language or ''},{agent},{recent},{prs},{openers}")


if __name__ == "__main__":
    main()
