"""Milestone 0: measure the dataset before any model is built. Prints counts only, no names."""
import sys
import time

import duckdb
from huggingface_hub import HfApi, hf_hub_download

RELEASE = "hao-li/AIDev"


def main() -> None:
    sha = HfApi().dataset_info(RELEASE).sha
    con = duckdb.connect()
    con.execute("SET preserve_insertion_order=false")
    for name in ["pull_request", "all_pull_request", "pr_timeline", "pr_commits", "repository", "all_repository",
                 "all_user", "related_issue"]:
        path = hf_hub_download(RELEASE, f"{name}.parquet", repo_type="dataset", revision=sha)
        con.execute(f"CREATE VIEW {name}_file AS FROM read_parquet('{path}')")

    def show(title: str, sql: str) -> None:
        start = time.time()
        print(f"\n## {title}")
        try:
            con.sql(sql).show(max_rows=60, max_width=240)
        except duckdb.Error as error:
            print("ERROR", str(error)[:500])
        print(f"({time.time() - start:.0f}s)")
        sys.stdout.flush()

    for src in ["pull_request", "all_pull_request"]:
        con.execute(f"""CREATE TABLE {src} AS SELECT id, number, agent, user_id, repo_id::BIGINT AS repo_id, state,
            split_part(repo_url, '/repos/', 2) AS repo_name, "user" AS login,
            created_at::TIMESTAMPTZ AS created_at, closed_at::TIMESTAMPTZ AS closed_at,
            merged_at::TIMESTAMPTZ AS merged_at, length(title) AS title_length, length(body) AS body_length
            FROM {src}_file""")
        show(f"{src}: size", f"""SELECT count(*) n, count(DISTINCT id) ids, count(DISTINCT repo_id) repos,
            count(DISTINCT user_id) users, count(*) - count(repo_id) no_repo, min(created_at) first_open,
            max(created_at) last_open, max(closed_at) last_close, max(merged_at) last_merge,
            sum((merged_at < created_at)::INT) merged_before_open, sum((body_length IS NULL)::INT) no_body FROM {src}""")
        show(f"{src}: agent", f"""SELECT agent, count(*) n, avg((merged_at IS NOT NULL)::INT) merged,
            avg((state='open')::INT) still_open, min(created_at) first, max(created_at) last,
            count(DISTINCT user_id) users, count(DISTINCT repo_id) repos, median(body_length) body
            FROM {src} GROUP BY 1 ORDER BY 2 DESC""")
        show(f"{src}: month", f"""SELECT date_trunc('month', created_at)::DATE m, count(*) n,
            avg((merged_at IS NOT NULL)::INT) merged, avg((state='open')::INT) still_open,
            sum((agent='OpenAI_Codex')::INT) codex, sum((agent='Copilot')::INT) copilot,
            sum((agent='Devin')::INT) devin, sum((agent='Cursor')::INT) cursor,
            sum((agent='Claude_Code')::INT) claude FROM {src} GROUP BY 1 ORDER BY 1""")
        show(f"{src}: last days", f"""SELECT created_at::DATE d, count(*) n, avg((merged_at IS NOT NULL)::INT) merged
            FROM {src} GROUP BY 1 ORDER BY 1 DESC LIMIT 12""")
        show(f"{src}: last known endings", f"""SELECT closed_at::DATE d, count(*) n FROM {src}
            GROUP BY 1 ORDER BY 1 DESC NULLS LAST LIMIT 12""")
        for days in (14, 30, 60):
            show(f"{src}: window {days}", f"""WITH c AS (SELECT max(created_at) cutoff FROM {src}),
                k AS (SELECT p.* FROM {src} p, c WHERE created_at <= cutoff - INTERVAL {days} DAY)
                SELECT count(*) kept, avg((merged_at IS NULL OR merged_at > created_at + INTERVAL {days} DAY)::INT)
                not_merged, sum((merged_at > created_at + INTERVAL {days} DAY)::INT) late_merges FROM k""")
        show(f"{src}: were old PRs observed until the cutoff?", f"""SELECT date_trunc('month', created_at)::DATE m,
            count(*) n, max(closed_at) last_close, avg((closed_at IS NULL)::INT) still_open,
            sum((merged_at > created_at + INTERVAL 60 DAY)::INT) merged_after_60,
            sum((closed_at >= '2026-02-01')::INT) closed_since_feb, sum((closed_at >= '2025-12-01')::INT) closed_since_dec
            FROM {src} GROUP BY 1 ORDER BY 1""")
        show(f"{src}: hours to merge", f"""SELECT agent, quantile_cont(epoch(merged_at - created_at)/3600,
            [0.1,0.25,0.5,0.75,0.9,0.99]) q, avg((merged_at < created_at + INTERVAL 5 MINUTE)::INT) in_5_min
            FROM {src} WHERE merged_at IS NOT NULL GROUP BY 1""")
    show("overlap", """SELECT count(*) n, count(a.id) in_all, avg((a.merged_at IS NOT DISTINCT FROM p.merged_at)::INT)
        same_ending FROM pull_request p LEFT JOIN all_pull_request a ON a.id=p.id""")
    con.execute("CREATE TABLE repository AS FROM repository_file")
    show("repository", """SELECT count(*), min(stars), median(stars), max(stars), count(language), count(license),
        sum(is_forked::INT) forks FROM repository""")
    show("PRs without repository row", """SELECT count(*) FROM pull_request p
        LEFT JOIN repository r ON r.id=p.repo_id WHERE r.id IS NULL""")
    show("owner opens the PR", """SELECT lower(split_part(repo_name,'/',1))=lower(login) own, count(*),
        avg((merged_at IS NOT NULL)::INT) merged FROM pull_request GROUP BY 1""")
    con.execute("""CREATE TABLE timeline AS SELECT pr_id, event, commit_id, created_at::TIMESTAMPTZ created_at,
        length(message) message_length FROM pr_timeline_file""")
    show("timeline events", """SELECT event, count(*) n, count(DISTINCT pr_id) prs, count(created_at) with_date,
        count(commit_id) with_commit, count(message_length) with_message FROM timeline GROUP BY 1 ORDER BY 2 DESC""")
    show("timeline coverage", """SELECT count(DISTINCT p.id) prs, count(DISTINCT t.pr_id) with_timeline
        FROM pull_request p LEFT JOIN timeline t ON t.pr_id=p.id""")
    con.execute("""CREATE TABLE commits AS SELECT p.id, p.agent, p.merged_at IS NULL AS not_merged,
        count(*) FILTER (event='committed') all_commits,
        count(*) FILTER (event='committed' AND t.created_at <= p.created_at) before_open,
        count(*) FILTER (event='committed' AND t.created_at > p.created_at) after_open,
        count(*) FILTER (event='head_ref_force_pushed') force_pushes,
        count(*) FILTER (event='renamed') renames,
        count(*) FILTER (event='renamed' AND t.created_at <= p.created_at + INTERVAL 1 MINUTE) early_renames
        FROM pull_request p LEFT JOIN timeline t ON t.pr_id=p.id GROUP BY ALL""")
    show("commits by agent", """SELECT agent, count(*) n, avg((all_commits=0)::INT) none,
        avg((before_open>0)::INT) has_before, avg((after_open>0)::INT) has_after,
        avg((force_pushes>0)::INT) forced, avg((renames>0)::INT) renamed,
        median(before_open) med_before, median(after_open) med_after FROM commits GROUP BY 1 ORDER BY 2 DESC""")
    show("does a missing early commit reveal the ending?", """SELECT agent, before_open>0 has_before, force_pushes>0
        forced, count(*) n, avg(not_merged::INT) not_merged FROM commits GROUP BY ALL ORDER BY 1,2,3""")
    show("renamed", "SELECT agent, renames>0 renamed, count(*) n, avg(not_merged::INT) nm FROM commits GROUP BY ALL ORDER BY 1,2")
    show("samples of renamed and committed events", """SELECT event, left(message, 150) message, commit_id IS NOT NULL c
        FROM pr_timeline_file WHERE event IN ('renamed','committed','head_ref_force_pushed') LIMIT 12""")
    show("pr_commits coverage", "SELECT count(*) n, count(DISTINCT pr_id) prs FROM pr_commits_file")
    show("related issues", """SELECT source, count(*) n, count(DISTINCT pr_id) prs FROM related_issue_file GROUP BY 1""")


if __name__ == "__main__":
    main()
