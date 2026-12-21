select count(*) as n, sum(order_amount) as sales
from {{ ref('fct_order') }}
having count(*) <> 4 or sum(order_amount) is null or sum(order_amount) <> 280
