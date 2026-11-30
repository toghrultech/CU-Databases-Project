A project for area 9, "FLASHBACK: undo without a restore" for the MariaDB student database projects, 2026-09.

# flashback-drill

A disaster drill for MariaDB FLASHBACK: break a table the way it breaks in production, roll it
back from the binary log with `mariadb-binlog --flashback`, prove the data is back, and time
that against restoring a backup.

**Status:** the drill and the recovery tool work. The benchmark against a backup restore and the
experiments on FLASHBACK's limits come in the next commits.

## Requirements

Docker with Compose, `make`, and Python 3.13 or newer (standard library only). Developed against MariaDB 12.3.4 (the `mariadb:12.3.4` image).

## Setup

```sh
cp .env.example .env # the root password lives in .env
make up              # start MariaDB with the binlog settings FLASHBACK needs
make drill           # seed 100,000 customers, stage both disasters, roll back, verify
make down            # stop it and delete the data
```

## The drill

`make drill` reseeds the shop and runs two disasters. Each one goes through the same six steps:
snapshot the good data, break it, show the damage, find the bad transactions in the binary log,
roll them back, and compare every row with the snapshot.

### Disaster 1: `UPDATE` without a `WHERE`

[`sql/disaster_update.sql`](sql/disaster_update.sql) is `UPDATE accounts SET balance = 0`.

```
== 3. the damage
table          missing  unexpected
customers            0           0
accounts        100000      100000
orders               0           0
order_items          0           0
== 4. transactions since 2026-11-30 11:38:35
file                    start      stop  time                    rows  sql
mariadb-bin.000001   26443697  29456392  2026-11-30 11:38:35   100000  UPDATE accounts SET balance = 0
== 5. flashback
+ mariadb-binlog --flashback -d shop '--start-datetime=2026-11-30 11:38:35' /var/lib/mysql/mariadb-bin.000001 | mariadb shop
== 6. verify
table          missing  unexpected
customers            0           0
accounts             0           0
orders               0           0
order_items          0           0
RECOVERED
```

All 100,000 rows are back, including `updated_at`, which the statement never named.

### Disaster 2: the bad deployment

[`sql/disaster_deploy.sql`](sql/disaster_deploy.sql) is a migration of three statements: an
`UPDATE` of every order total, a `DELETE` of every cancelled order, and an `INSERT` of 20,000
orders that should not exist.

```
== 4. transactions since 2026-11-30 11:39:05
file                    start      stop  time                    rows  sql
mariadb-bin.000001   36539749  44573294  2026-11-30 11:39:05   200000  UPDATE orders SET total = total * 1.2
mariadb-bin.000001   44573294  45577614  2026-11-30 11:39:05    50000  DELETE FROM orders WHERE status = 'cancelled'
mariadb-bin.000001   45577614  45979490  2026-11-30 11:39:06    20000  INSERT INTO orders SELECT id + 1000000000, customer_id, 'new', total,
== 6. verify
table          missing  unexpected
customers            0           0
accounts             0           0
orders               0           0
order_items     100000           0
NOT FULLY RECOVERED
```

`orders` is back exactly. `order_items` is still missing 100,000 rows. Deleting the 50,000
orders removed their items through `ON DELETE CASCADE`, and InnoDB does that inside the storage
engine without writing row events for it: the binlog holds 50,000 deleted rows for that
statement, all of them orders. FLASHBACK can only reverse what the binlog recorded, so the
orders return without their items. Only the row-by-row check shows this; the flashback
itself reports no error.

## The tool

[`fb.py`](fb.py) wraps the three steps of a recovery. It runs the MariaDB programs inside the
container through [`container.py`](container.py) and prints the `mariadb-binlog` command it uses.
The binlog reader is [`transactions.py`](transactions.py).

```sh
./fb.py snapshot                         # copy the tables as the known-good state
./fb.py transactions --since '2026-11-30 11:39:00'   # list transactions: file, positions, time, rows, SQL
./fb.py undo --since '2026-11-30 11:39:05'     # undo everything from that second onwards
./fb.py undo --file mariadb-bin.000001 --start 36539749                    # undo from a position onwards
./fb.py undo --file mariadb-bin.000001 --start 36539749 --stop 44573294    # undo one transaction
./fb.py undo --file mariadb-bin.000001 --start 36539749 --table orders     # undo in one table only
./fb.py verify                           # compare every row with the snapshot
```

- **transactions** reads the binlog with `mariadb-binlog --base64-output=decode-rows`. MariaDB writes
  the original statement next to its row events (`binlog_annotate_row_events`, on by default),
  which is how the listing can show the SQL that did the damage.
- **undo** runs `mariadb-binlog --flashback`, which turns each `INSERT` into a `DELETE`, each
  `DELETE` into an `INSERT`, swaps the before and after image of each `UPDATE`, and emits the
  events in reverse order. The output is piped into the `mariadb` client.
- **verify** runs [`sql/verify.sql`](sql/verify.sql), which uses `EXCEPT` in both directions
  between each table and its snapshot.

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
