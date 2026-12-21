select
    o.order_id,
    o.customer_id,
    o.order_date,
    c.region,
    o.order_amount
from {{ ref('stg_orders') }} as o
inner join {{ ref('dim_customer') }} as c
    on o.customer_id = c.customer_id
where o.order_status = 'COMPLETE'
    and o.order_amount >= 0
