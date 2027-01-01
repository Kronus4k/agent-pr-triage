{# Patterns use no backslash, because DuckDB and Snowflake read it in a different way. #}
{% macro has(text, pattern) -%}
    {%- if target.type == 'snowflake' -%} case when regexp_instr({{ text }}, '{{ pattern }}') > 0 then 1 else 0 end
    {%- else -%} case when regexp_matches({{ text }}, '{{ pattern }}') then 1 else 0 end
    {%- endif -%}
{%- endmacro %}

{% macro count_of(text, pattern) -%}
    {%- if target.type == 'snowflake' -%} regexp_count({{ text }}, '{{ pattern }}')
    {%- else -%} len(regexp_extract_all({{ text }}, '{{ pattern }}'))
    {%- endif -%}
{%- endmacro %}

{# Snowflake replaces all matches by default. DuckDB needs the option g. #}
{% macro without(text, pattern) -%}
    {%- if target.type == 'snowflake' -%} regexp_replace({{ text }}, '{{ pattern }}', ' ')
    {%- else -%} regexp_replace({{ text }}, '{{ pattern }}', ' ', 'g')
    {%- endif -%}
{%- endmacro %}
