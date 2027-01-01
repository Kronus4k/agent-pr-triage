{#
  Count what happened to earlier PRs of the same repository, author or agent before each PR opened.

  Each PR becomes a few dated events: it opens, it ends. Later it leaves the "last 30 days" window.
  Each PR we want to score also asks one question at its opening time. A running sum over the events
  answers all questions in one pass.

  At the same second, questions come first (step 0). So a PR never counts itself or anything that
  happens at the same moment or later.

  keys:   columns that name the group, for example ['repo_id']
  prefix: start of the new column names, for example 'repo'
  where:  which PRs belong to the history
#}
{% macro history_before(keys, prefix, where='true') %}
{% set group = keys | join(', ') %}
{# Written out each time, because Snowflake does not document a named window. #}
{% set so_far = 'partition by ' ~ group ~ ' order by happened_at, step rows between unbounded preceding and current row' %}
with wanted as (
    select distinct {{ group }} from {{ ref('stg_pull_requests') }}
    where is_in_scope and {{ where }}{% for key in keys %} and {{ key }} is not null{% endfor %}
),

prs as (
    select p.* from {{ ref('stg_pull_requests') }} as p
    inner join wanted as w on {% for key in keys %}p.{{ key }} = w.{{ key }}{{ ' and ' if not loop.last }}{% endfor %}
    where {{ where }}
),

events as (
    select {{ group }}, pr_id, opened_at as happened_at, 0 as step,
        0 as opened, 0 as merged, 0 as rejected, 0 as opened_30d, 0 as merged_30d, 0 as rejected_30d,
        cast(null as decimal(18, 6)) as log_hours
    from prs where is_in_scope
    union all
    select {{ group }}, null, opened_at, 1, 1, 0, 0, 1, 0, 0, null from prs
    union all
    select {{ group }}, null, {{ dbt.dateadd('day', 30, 'opened_at') }}, 1, 0, 0, 0, -1, 0, 0, null from prs
    union all
    select {{ group }}, null, ended_at, 2, 0, is_merged, 1 - is_merged, 0, is_merged, 1 - is_merged,
        -- An exact decimal, so the sum does not depend on the order of the rows.
        cast(case when is_merged = 1 then ln(1 + {{ dbt.datediff('opened_at', 'ended_at', 'second') }} / cast(3600 as double precision)) end
            as decimal(18, 6))
    from prs where ended_at is not null
    union all
    select {{ group }}, null, {{ dbt.dateadd('day', 30, 'ended_at') }}, 2, 0, 0, 0, 0, -is_merged, is_merged - 1, null
    from prs where ended_at is not null
),

running as (
    select pr_id, step, happened_at,
        {% for measure in ['opened', 'merged', 'rejected', 'opened_30d', 'merged_30d', 'rejected_30d', 'log_hours'] -%}
        sum({{ measure }}) over ({{ so_far }}) as total_{{ measure }},
        {% endfor -%}
        min(case when opened = 1 then happened_at end) over ({{ so_far }}) as first_opened_at,
        max(case when opened = 1 then happened_at end) over ({{ so_far }}) as last_opened_at
    from events
)

select
    pr_id,
    total_opened as {{ prefix }}_opened,
    total_merged as {{ prefix }}_merged,
    total_rejected as {{ prefix }}_rejected,
    total_opened - total_merged - total_rejected as {{ prefix }}_still_open,
    cast(total_merged as double precision) / nullif(total_merged + total_rejected, 0) as {{ prefix }}_merged_share,
    total_opened_30d as {{ prefix }}_opened_30d,
    cast(total_merged_30d as double precision) / nullif(total_merged_30d + total_rejected_30d, 0)
        as {{ prefix }}_merged_share_30d,
    cast(total_log_hours as double precision) / nullif(total_merged, 0) as {{ prefix }}_log_hours_to_merge,
    {{ dbt.datediff('first_opened_at', 'happened_at', 'second') }} / cast(86400 as double precision)
        as {{ prefix }}_days_since_first,
    {{ dbt.datediff('last_opened_at', 'happened_at', 'second') }} / cast(86400 as double precision)
        as {{ prefix }}_days_since_last
from running
where step = 0
{% endmacro %}
