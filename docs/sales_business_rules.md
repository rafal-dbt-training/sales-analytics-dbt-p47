{% docs sales_business_rules %}
Count only COMPLETE orders matched to a known customer with an amount of zero or more.
Order 1003 was cancelled. Order 1006 has no matching customer for ID 999.
Order 1007 has a negative amount. All three remain in staging and are excluded from revenue.
{% enddocs %}
