{# The raw dates are text with a time zone. Both platforms return UTC without a zone. #}
{% macro utc(column) %}{{ return(adapter.dispatch('utc')(column)) }}{% endmacro %}
{% macro default__utc(column) %}({{ column }}::timestamptz at time zone 'UTC'){% endmacro %}
{% macro snowflake__utc(column) %}convert_timezone('UTC', {{ column }}::timestamp_tz)::timestamp_ntz{% endmacro %}

{# The label setting in one place. #}
{% macro label_deadline(opened_at) %}{{ dbt.dateadd('day', var('label_window_days'), opened_at) }}{% endmacro %}
