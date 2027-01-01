select p.pr_id
from {{ ref('stg_pull_requests') }} as p
inner join {{ source('raw', 'all_pull_request') }} as r on p.pr_id = r.id
where (p.ended_at is null) <> (r.closed_at is null and r.merged_at is null)
