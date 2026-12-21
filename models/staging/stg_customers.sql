select
    cast(customer_id as number(38, 0)) as customer_id,
    trim(customer_name) as customer_name,
    upper(trim(region)) as region
from {{ source('sales_raw', 'raw_customers') }}
