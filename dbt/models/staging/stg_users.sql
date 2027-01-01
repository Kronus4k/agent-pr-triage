-- Followers are left out: they are values from the collection date. The account date never changes.
select id as author_id, min({{ utc('created_at') }}) as account_created_at
from {{ source('raw', 'all_user') }}
where id is not null
group by 1
