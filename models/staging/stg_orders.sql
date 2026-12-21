select
    cast(order_id as number(38, 0)) as order_id,
    cast(customer_id as number(38, 0)) as customer_id,
    cast(order_date as date) as order_date,
    upper(trim(status)) as order_status,
    cast(order_amount as number(18, 2)) as order_amount
from {{ source('sales_raw', 'raw_orders') }}
