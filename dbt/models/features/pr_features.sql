-- One row per PR in scope. Every feature is known when the PR opens. The reason is in pr_features.yml.
select
    p.pr_id,
    p.repo_id,
    p.opened_at,
    l.label_is_known,
    l.is_not_merged,

    p.agent,
    p.pr_number,
    extract(hour from p.opened_at) as opened_hour_utc,
    mod({{ dbt.datediff("cast('2024-01-01' as timestamp)", 'p.opened_at', 'day') }}, 7) as opened_weekday,
    case when p.author_is_bot then 1 else 0 end as author_is_bot,
    case when p.author_is_owner then 1 else 0 end as author_is_owner,
    case when not p.author_is_bot and u.account_created_at <= p.opened_at
        then {{ dbt.datediff('u.account_created_at', 'p.opened_at', 'day') }} end as author_account_days,
    r.repo_language,
    case when r.repo_is_fork then 1 else 0 end as repo_is_fork,

    repo.repo_opened,
    repo.repo_still_open,
    repo.repo_merged_share,
    repo.repo_opened_30d,
    repo.repo_merged_share_30d,
    repo.repo_log_hours_to_merge,
    repo.repo_days_since_first,
    repo.repo_days_since_last,

    author.author_opened,
    author.author_still_open,
    author.author_merged_share,
    author.author_opened_30d,
    author.author_merged_share_30d,

    author_repo.author_repo_opened,
    author_repo.author_repo_still_open,
    author_repo.author_repo_merged_share,
    author_repo.author_repo_days_since_last,

    agent_repo.agent_repo_opened,
    agent_repo.agent_repo_merged_share
from {{ ref('stg_pull_requests') }} as p
inner join {{ ref('int_labels') }} as l on p.pr_id = l.pr_id
left join {{ ref('stg_repositories') }} as r on p.repo_id = r.repo_id
left join {{ ref('stg_users') }} as u on p.author_id = u.author_id
left join {{ ref('int_repo_history') }} as repo on p.pr_id = repo.pr_id
left join {{ ref('int_author_history') }} as author on p.pr_id = author.pr_id
left join {{ ref('int_author_repo_history') }} as author_repo on p.pr_id = author_repo.pr_id
left join {{ ref('int_agent_repo_history') }} as agent_repo on p.pr_id = agent_repo.pr_id
