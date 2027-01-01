select 1 as problem
where (select count(*) from {{ ref('pr_features') }}) <> (select count(*) from {{ source('raw', 'pull_request') }})
