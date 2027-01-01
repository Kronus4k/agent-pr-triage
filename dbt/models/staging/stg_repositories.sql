-- Stars and forks are left out: they are values from the collection date, not from the PR date.
select id as repo_id, language as repo_language, is_forked as repo_is_fork
from {{ source('raw', 'repository') }}
