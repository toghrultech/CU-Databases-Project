-- Fills the shop with @n customers, @n accounts, 2*@n orders and 4*@n order items.
-- Every value is computed from the row number, so two seeds of the same size are identical.
-- seq_1_to_N is MariaDB's Sequence engine: a virtual table of the integers 1..N.

SET foreign_key_checks = 0;
TRUNCATE order_items; TRUNCATE orders; TRUNCATE accounts; TRUNCATE customers;
SET foreign_key_checks = 1;

INSERT INTO customers
SELECT seq, CONCAT('user', seq, '@example.com'), CONCAT('Customer ', seq),
       '2025-01-01' + INTERVAL seq MINUTE
FROM seq_1_to_10000000 WHERE seq <= @n;

INSERT INTO accounts
SELECT seq, (seq * 7919) % 500000 / 100, '2026-01-01' + INTERVAL seq SECOND
FROM seq_1_to_10000000 WHERE seq <= @n;

INSERT INTO orders
SELECT seq, 1 + (seq * 31) % @n, ELT(1 + seq % 4, 'new', 'paid', 'shipped', 'cancelled'),
       0, '2026-01-01' + INTERVAL seq MINUTE
FROM seq_1_to_20000000 WHERE seq <= 2 * @n;

INSERT INTO order_items
SELECT o.id, l.seq, CONCAT('SKU-', (o.id * l.seq) % 1000), 1 + (o.id + l.seq) % 5,
       5 + (o.id * 13 + l.seq) % 9000 / 100
FROM orders o JOIN seq_1_to_2 l;

UPDATE orders o
SET total = (SELECT SUM(qty * unit_price) FROM order_items i WHERE i.order_id = o.id);
