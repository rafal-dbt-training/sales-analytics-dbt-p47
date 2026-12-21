EXECUTE IMMEDIATE $$
DECLARE
  mismatch EXCEPTION (-20001, 'Sales KPI mismatch');
  n NUMBER;
  matching NUMBER;
  northern NUMBER;
  southern NUMBER;
  amount NUMBER(18,2);
BEGIN
  SELECT COUNT(*), COUNT(DISTINCT order_id),
         COUNT_IF(order_id IN (1001,1002,1004,1005)), SUM(order_amount)
    INTO :n, :matching, :northern, :amount
    FROM FCT_ORDER;
  IF (n <> 4 OR matching <> 4 OR COALESCE(northern,0) <> 4 OR COALESCE(amount,0) <> 280) THEN
    RAISE mismatch;
  END IF;
  SELECT COUNT(*),
         COUNT_IF(region = 'NORTH' AND order_count = 3 AND total_revenue = 230.00),
         COUNT_IF(region = 'SOUTH' AND order_count = 1 AND total_revenue = 50.00)
    INTO :n, :northern, :southern
    FROM MART_REVENUE_BY_REGION;
  IF (n <> 2 OR COALESCE(northern,0) <> 1 OR COALESCE(southern,0) <> 1) THEN
    RAISE mismatch;
  END IF;
  RETURN 'KPI PASS';
END;
$$;
