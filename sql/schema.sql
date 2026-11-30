-- A small shop. Loaded once, when the container first starts.

CREATE TABLE customers (
  id         INT UNSIGNED PRIMARY KEY,
  email      VARCHAR(100) NOT NULL UNIQUE,
  name       VARCHAR(100) NOT NULL,
  created_at DATETIME     NOT NULL
);

-- 1-to-1 with customers
-- separate because customers don't need constant logging with binlog_row_image = FULL
CREATE TABLE accounts (
  customer_id INT UNSIGNED  PRIMARY KEY,
  balance     DECIMAL(12,2) NOT NULL,
  updated_at  TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (customer_id) REFERENCES customers (id)
);

-- The target of the bad deployment.
CREATE TABLE orders (
  id          INT UNSIGNED  PRIMARY KEY,
  customer_id INT UNSIGNED  NOT NULL,
  status      ENUM ('new', 'paid', 'shipped', 'cancelled') NOT NULL,
  total       DECIMAL(10,2) NOT NULL,
  placed_at   DATETIME      NOT NULL,
  FOREIGN KEY (customer_id) REFERENCES customers (id)
);

-- Deleting an order deletes its items through the foreign key.
CREATE TABLE order_items (
  order_id   INT UNSIGNED      NOT NULL,
  line_no    TINYINT UNSIGNED  NOT NULL,
  sku        VARCHAR(20)       NOT NULL,
  qty        SMALLINT UNSIGNED NOT NULL,
  unit_price DECIMAL(8,2)      NOT NULL,
  PRIMARY KEY (order_id, line_no),
  FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE
);
