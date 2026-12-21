{% macro pct_of_target(actual, target) %}
    round(coalesce({{ actual }}, 0) * 100 / nullif({{ target }}, 0), 2)
{% endmacro %}
