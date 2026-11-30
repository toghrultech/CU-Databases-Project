A project for area 9, "FLASHBACK: undo without a restore" for the MariaDB student database projects, 2026-09.

# flashback-drill

A disaster drill for MariaDB FLASHBACK: break a table the way it breaks in production, roll it
back from the binary log with `mariadb-binlog --flashback`, prove the data is back, and time
that against restoring a backup.

**Status:** the server, schema and data are in place. The drill itself comes in the next commits.

## Requirements

Docker with Compose, and `make`. Developed against MariaDB 12.3.4 (the `mariadb:12.3.4` image).

## Setup

```sh
cp .env.example .env # the root password lives in .env
make up              # start MariaDB with the binlog settings FLASHBACK needs
make seed            # load 100,000 customers; `make seed N=1000000` for more
make down            # stop it and delete the data
```

## What FLASHBACK needs from the server

[`conf/flashback.cnf`](conf/flashback.cnf) is the whole configuration:

| Setting | Why |
|---|---|
| `log_bin` | FLASHBACK reads the binary log. Without one there is nothing to reverse. |
| `binlog_format = ROW` | Row events hold the changed rows. Statement events hold only the SQL text. |
| `binlog_row_image = FULL` | Reversing an `UPDATE` needs every column of the row as it was before. |

## Data model

[`sql/schema.sql`](sql/schema.sql) is a small shop with four InnoDB tables.

```
customers 1 ── 1 accounts
    1
    │
    n
  orders 1 ── n order_items   (ON DELETE CASCADE)
```

Each table is there to be broken in a particular way:

- `accounts` holds one balance per customer. It is the target of the `UPDATE` without a `WHERE`.
  Its `updated_at` column changes by itself on every update, so a correct rollback has to
  restore a column the bad statement never mentioned.
- `orders` is the target of the bad deployment, which both rewrites and deletes rows.
- `order_items` hangs off `orders` with `ON DELETE CASCADE`, so deleting an order removes rows
  in a second table that the statement never named.
- `customers` is never damaged. It gives the other tables foreign keys to satisfy while
  FLASHBACK re-inserts rows.

[`sql/seed.sql`](sql/seed.sql) fills the tables from MariaDB's Sequence engine. Every value is
computed from the row number, so the data needs no download and two seeds of the same size are
identical.
