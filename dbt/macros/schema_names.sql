{# Use the plain schema name, for example FEATURES and not MAIN_FEATURES. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
  {{ target.schema if custom_schema_name is none else custom_schema_name | trim }}
{%- endmacro %}
