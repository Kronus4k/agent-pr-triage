-- One row per PR of an AI agent in any repository. Repositories outside our scope only add history.
with source as (
    select
        id as pr_id,
        "NUMBER" as pr_number,
        agent,
        user_id as author_id,
        lower("USER") as author_login,
        repo_id,
        lower(split_part(split_part(repo_url, '/repos/', 2), '/', 1)) as repo_owner,
        {{ utc('created_at') }} as opened_at,
        {{ utc('closed_at') }} as closed_at,
        {{ utc('merged_at') }} as merged_at
    from {{ source('raw', 'all_pull_request') }}
)

select
    s.pr_id,
    s.pr_number,
    s.agent,
    s.author_id,
    -- Agents that open PRs with their own bot account hide the person behind them.
    (s.author_login like '%[bot]' or s.author_login in ('copilot', 'claude')) as author_is_bot,
    s.author_login = s.repo_owner as author_is_owner,
    s.repo_id,
    s.opened_at,
    s.merged_at,
    -- A few PRs have an ending before their opening. Such an ending must not count as earlier history.
    -- No greatest() here: with an empty value DuckDB and Snowflake give different results.
    case
        when coalesce(s.merged_at, s.closed_at) < s.opened_at then s.opened_at
        else coalesce(s.merged_at, s.closed_at)
    end as ended_at,
    case when s.merged_at is not null then 1 else 0 end as is_merged,
    i.id is not null as is_in_scope
from source as s
left join {{ source('raw', 'pull_request') }} as i on s.pr_id = i.id
