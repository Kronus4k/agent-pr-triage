-- Count the history again for 300 PRs with a plain join that looks strictly before the opening.
with picked as (
    select * from {{ ref('pr_features') }}
    qualify row_number() over (order by mod(pr_id, 9973), pr_id) <= 300
),

recount as (
    select
        f.pr_id,
        count(h.pr_id) as opened,
        coalesce(sum(case when h.ended_at < f.opened_at then h.is_merged end), 0) as merged,
        count(case when h.ended_at < f.opened_at then 1 end) as ended,
        count(case when h.opened_at >= {{ dbt.dateadd('day', -30, 'f.opened_at') }} then 1 end) as opened_30d
    from picked as f
    left join {{ ref('stg_pull_requests') }} as h on f.repo_id = h.repo_id and h.opened_at < f.opened_at
    group by f.pr_id
)

select f.pr_id
from picked as f
inner join recount as r on f.pr_id = r.pr_id
where f.repo_opened is distinct from r.opened
   or f.repo_still_open is distinct from r.opened - r.ended
   or f.repo_opened_30d is distinct from r.opened_30d
   or abs(coalesce(f.repo_merged_share, -1) - coalesce(r.merged * 1.0 / nullif(r.ended, 0), -1)) > 0.000001
