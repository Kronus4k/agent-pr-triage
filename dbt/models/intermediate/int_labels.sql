-- The question of version 1: is this PR still without a merge when the window ends?
-- The label stays empty when the window ends after the dataset cutoff, also for PRs that are merged already.
select
    pr_id,
    opened_at,
    {{ label_deadline('opened_at') }} <= cast('{{ var("dataset_cutoff") }}' as timestamp) as label_is_known,
    case
        when {{ label_deadline('opened_at') }} > cast('{{ var("dataset_cutoff") }}' as timestamp) then null
        when merged_at <= {{ label_deadline('opened_at') }} then 0
        else 1
    end as is_not_merged
from {{ ref('stg_pull_requests') }}
where is_in_scope
