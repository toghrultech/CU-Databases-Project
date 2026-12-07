-- Row-by-row comparison of each table with its snapshot.
--   missing:    rows the snapshot has and the table no longer has
--   unexpected: rows the table has and the snapshot never had
-- A changed row counts once in each column. Recovery is correct when every number is 0.

-- EXCEPT builds a temporary table. Letting it stay in memory makes this about ten times faster.
SET tmp_memory_table_size = 1 << 30, max_heap_table_size = 1 << 30;

SELECT 'customers',
  (SELECT COUNT(*) FROM (SELECT * FROM snapshot.customers EXCEPT SELECT * FROM shop.customers) m),
  (SELECT COUNT(*) FROM (SELECT * FROM shop.customers EXCEPT SELECT * FROM snapshot.customers) u)
UNION ALL SELECT 'accounts',
  (SELECT COUNT(*) FROM (SELECT * FROM snapshot.accounts EXCEPT SELECT * FROM shop.accounts) m),
  (SELECT COUNT(*) FROM (SELECT * FROM shop.accounts EXCEPT SELECT * FROM snapshot.accounts) u)
UNION ALL SELECT 'orders',
  (SELECT COUNT(*) FROM (SELECT * FROM snapshot.orders EXCEPT SELECT * FROM shop.orders) m),
  (SELECT COUNT(*) FROM (SELECT * FROM shop.orders EXCEPT SELECT * FROM snapshot.orders) u)
UNION ALL SELECT 'order_items',
  (SELECT COUNT(*) FROM (SELECT * FROM snapshot.order_items EXCEPT SELECT * FROM shop.order_items) m),
  (SELECT COUNT(*) FROM (SELECT * FROM shop.order_items EXCEPT SELECT * FROM snapshot.order_items) u);
