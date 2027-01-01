-- One row per PR with a known opening state. All facts come from the first title, the first text and the first draft state.
with texts as (
    select
        pr_id,
        is_draft,
        title,
        body,
        lower(title) as small_title,
        lower(body) as small_body
    from {{ source('raw', 'opening_text') }}
    where status = 'found'
),

kinds as (
    select
        pr_id,
        -- "feat(api): add login" has the kind "feat". The old and the long spelling count as the same kind.
        case
            {% for kind, words in {
                'feat': 'feat|feature', 'fix': 'fix|bugfix|hotfix', 'docs': 'docs|doc', 'chore': 'chore',
                'refactor': 'refactor', 'test': 'test|tests', 'ci': 'ci', 'build': 'build|deps', 'perf': 'perf',
                'style': 'style', 'revert': 'revert'}.items() %}
            when {{ has('small_title', '^(' ~ words ~ ')([(][^)]*[)])?!?:') }} = 1 then '{{ kind }}'
            {% endfor %}
            else 'none'
        end as title_kind
    from texts
)

select
    t.pr_id,
    case when t.is_draft then 1 else 0 end as opened_as_draft,
    k.title_kind,
    length(t.title) as title_length,
    {{ has('t.small_title', '^[^a-z]*(wip|draft|do not merge|dnm)([^a-z]|$)') }} as title_says_unfinished,
    {{ has('t.small_title', '(^|[^a-z])(bump|upgrade|update)s? .* (to|from) v?[0-9]') }} as title_is_version_update,
    {{ has('t.title', '(^|[^A-Za-z0-9])([A-Z][A-Z0-9]+-[0-9]+|#[0-9]+)') }} as title_has_ticket,
    length(t.body) as text_length,
    {{ count_of('t.body', '(^|[\n])#+ ') }} as text_headings,
    {{ count_of('t.body', '[-*] [[] []]') }} as text_open_tasks,
    {{ count_of('t.body', '[-*] [[][xX][]]') }} as text_done_tasks,
    {{ count_of('t.body', '```') }} as text_code_marks,
    {{ count_of('t.body', 'https?://') }} as text_links,
    {{ has('t.small_body', '(^|[^a-z])(close|closes|closed|fix|fixes|fixed|resolve|resolves|resolved):? ([a-z0-9_./-]*#[0-9]+|https://github.com/[^ ]+/issues/[0-9]+)') }}
        as text_closes_issue,
    {{ has('t.small_body', '(^|[^a-z])tests?([^a-z]|$)') }} as text_names_tests,
    {{ has('t.small_body', '(<img |![[])') }} as text_has_image,
    {{ has('t.small_body', 'breaking change') }} as text_names_breaking_change
from texts as t
inner join kinds as k on t.pr_id = k.pr_id
