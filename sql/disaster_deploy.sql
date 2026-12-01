-- A release ships a "cleanup" migration. Each statement commits on its own.

-- Meant to add 20% tax to today's new orders. The filter was left out.
UPDATE orders SET total = total * 1.2;

-- Meant to purge cancelled orders older than five years. Purges all of them,
-- and the foreign key deletes their order_items along with them.
DELETE FROM orders WHERE status = 'cancelled';

-- Meant to load one test order. Loads a copy of every tenth order.
INSERT INTO orders
SELECT id + 1000000000, customer_id, 'new', total, NOW() FROM orders WHERE id % 10 = 0;
