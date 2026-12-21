select m.region, m.total_revenue, t.target_revenue,
    {{ pct_of_target('m.total_revenue', 't.target_revenue') }} as pct_of_target
from {{ ref('mart_revenue_by_region') }} m
left join {{ ref('region_targets') }} t on m.region=t.region
