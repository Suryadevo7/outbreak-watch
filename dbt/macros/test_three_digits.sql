{# generic test: every value is exactly 3 digits #}
{% test three_digits(model, column_name) %}
select * from {{ model }} where not regexp_full_match({{ column_name }}, '\d{3}')
{% endtest %}
