A project for area 9, "FLASHBACK: undo without a restore" for the MariaDB student database projects, 2026-09.

# flashback-drill

A disaster drill for MariaDB FLASHBACK: break a table the way it breaks in production, roll it
back from the binary log with `mariadb-binlog --flashback`, prove the data is back, and time
that against restoring a backup.

## Requirements

Docker with Compose, `make`, and Python 3.13 or newer. The drill uses the standard library only;
the benchmark report needs [uv](https://docs.astral.sh/uv/), which installs matplotlib. Developed against MariaDB 12.3.4 (the `mariadb:12.3.4` image).

## Setup

```sh
cp .env.example .env # the root password lives in .env
make up              # start MariaDB with the binlog settings FLASHBACK needs
make drill           # seed 100,000 customers, stage both disasters, roll back, verify
make limits          # show what FLASHBACK cannot undo, one experiment at a time (about 30 seconds)
make bench           # time FLASHBACK against two kinds of restore (about 17 minutes)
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
+ mariadb-binlog --flashback -d shop '--start-datetime=2026-11-30 11:38:35' /var/lib/mysql/mariadb-bin.000001 | mariadb --max-allowed-packet=1G --skip-print-query-on-error shop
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

## Benchmark: FLASHBACK against restoring a backup

`make bench` runs [`bench.py`](bench.py), which writes every run to
[`results/benchmark.csv`](results/benchmark.csv), and [`report.py`](report.py), which produces
the table and chart below.

### Method

- **Disaster:** `UPDATE accounts SET balance = 0 WHERE customer_id <= D`. With `D` equal to the
  number of customers it is the `UPDATE` without a `WHERE`.
- **Three recoveries**, each timed from the moment the command starts until it returns:
  - *flashback*: `mariadb-binlog --flashback --start-position=…` piped into `mariadb`, from the
    binlog position recorded just before the disaster.
  - *dump restore*: replaying a `mariadb-dump` of the `shop` database, with `sql_log_bin = 0`.
  - *physical restore*: stopping the server, `mariadb-backup --copy-back` into an emptied data
    directory, starting the server, and waiting until it accepts a connection
    ([`backup.py`](backup.py)).
- **Both restores get their best case.** The backups are taken right before the disaster, so
  neither has to replay binlogs afterwards to catch up. A real restore has that extra step.
- **Two things vary:** the size of the shop with every account damaged, and the number of
  damaged rows in a shop of one size.
- **Five runs per cell.** The three methods take turns within a run. After every recovery
  `sql/verify.sql` compares all four tables with the snapshot, and the benchmark stops if
  anything differs. All 90 recoveries passed.
- **Not timed:** taking the backups, finding the binlog position, and the verification.
- **Machine:** Apple M2 Pro, 16 GB, macOS 26.1. Docker 29.8.2 in OrbStack with 12 CPUs and
  8 GB. MariaDB 12.3.4 with its default settings plus `conf/flashback.cnf`.

### Results

Seconds to recover: median of five runs, with the fastest and slowest run in brackets.

| customers | damaged rows | flashback | dump restore | physical restore |
|---:|---:|---:|---:|---:|
| 10,000 | 10,000 | 0.13 (0.13–0.25) | 0.51 (0.44–2.23) | 2.46 (2.12–3.79) |
| 100,000 | 100 | 0.11 (0.10–0.12) | 2.15 (2.01–4.01) | 2.32 (1.80–3.45) |
| 100,000 | 1,000 | 0.11 (0.10–0.11) | 2.04 (2.01–2.31) | 2.31 (1.69–3.72) |
| 100,000 | 10,000 | 0.12 (0.12–0.13) | 2.02 (2.00–2.21) | 2.65 (1.95–2.86) |
| 100,000 | 100,000 | 0.30 (0.29–0.33) | 2.10 (2.08–2.69) | 3.39 (2.65–3.56) |
| 1,000,000 | 1,000,000 | 2.25 (2.21–2.39) | 20.51 (19.61–21.90) | 9.76 (9.05–10.45) |

![Recovery time by shop size and by damaged rows](results/benchmark.png)

### What the numbers say

- **FLASHBACK time follows the size of the mistake.** In a shop of 100,000 customers it takes
  0.11 s for 100 damaged rows and 0.30 s for 100,000. About 0.1 s of every figure is the cost of
  starting `docker compose exec`, so the small cases are at that floor.
- **Restore time follows the size of the database.** In the same shop the dump restore takes
  about 2 s whether 100 rows are damaged or 100,000.
- **With every account damaged, FLASHBACK was the fastest at all three sizes.** At 1,000,000
  customers it took 2.25 s, against 9.76 s for the physical restore and 20.51 s for the dump
  restore.
- **The physical restore overtakes the dump restore as the data grows.** It takes over 2 s even
  for the smallest shop, because it has to stop and start the server, and it is the only method
  of the three that takes the server down.
- **The disaster here touches one table that holds an eighth of the rows.** A disaster that
  rewrites most of the database gives FLASHBACK more rows to reverse, and this benchmark does
  not measure that case.

## What FLASHBACK needs from the server

[`conf/flashback.cnf`](conf/flashback.cnf) is the whole configuration:

| Setting | Why |
|---|---|
| `log_bin` | FLASHBACK reads the binary log. Without one there is nothing to reverse. |
| `binlog_format = ROW` | Row events hold the changed rows. Statement events hold only the SQL text. |
| `binlog_row_image = FULL` | Reversing an `UPDATE` needs every column of the row as it was before. |
| `max_allowed_packet = 1G` | A flashback sends all rows of one statement as a single `BINLOG` statement. For the 1,000,000-row `UPDATE` that is 41 MB, and with the 16 MB default the server drops the connection (`Got a packet bigger than 'max_allowed_packet' bytes`) and nothing is rolled back. The client needs the same limit. |

## What FLASHBACK can and cannot undo

`make limits` runs [`limits.py`](limits.py): thirteen experiments that each break a fresh shop
in one way, run a flashback, and print the command's exit status next to what `verify` finds.
The full output is in [`results/limits.txt`](results/limits.txt); every line of the tables
below comes from it or from the drill.

**The rule that covers all of it: an exit status of 0 says the commands ran without an error.
It does not say the data is back. Compare the data afterwards.**

### It undoes

| What | Shown by |
|---|---|
| `UPDATE`, `DELETE` and `INSERT` logged as full row images, on tables with a primary key | the drill, and 90 verified recoveries in the benchmark |
| Columns the statement never named, such as `updated_at` | drill, disaster 1 |
| Rows a trigger wrote in the same statement | *-T on a statement that wrote to two tables*, the run without `-T` |

### It undoes nothing and reports success

| Situation | What happens |
|---|---|
| The change is not in the binary log (`sql_log_bin = 0` in that session; with `log_bin` off that is every change) | Exit 0, data unchanged. |
| `binlog_format = STATEMENT` | Exit 0, data unchanged. The log holds the SQL text and no rows. |
| `binlog_row_image = MINIMAL`, an `UPDATE` | Exit 0, data unchanged. |
| `binlog_row_image = MINIMAL`, a `DELETE` | Exit 0. The rows come back with their key only: `balance` is `0.00` and `updated_at` is the current time. |
| DDL: `TRUNCATE` | Exit 0, the 4,000 rows stay gone. The documentation says the same of `DROP` and `ALTER`. |
| Rows deleted through `ON DELETE CASCADE` | Exit 0, the parent rows return without their children (drill, disaster 2). |
| The binlog file has expired (`binlog_expire_logs_seconds`) | Exit 0, data unchanged. Retention is the length of the undo window. |

### It fails and changes nothing

| Situation | What happens |
|---|---|
| The reversed statement is bigger than `max_allowed_packet` | `ERROR 1153: Got a packet bigger than 'max_allowed_packet' bytes`. Every row of one statement travels as a single `BINLOG` statement. |
| A damaged row was deleted afterwards, and only the disaster is undone | `ERROR 1032: Can't find record in 'accounts'`. All 1,000 rows stay damaged. |
| `-T accounts` on a statement that also wrote to a second table through a trigger | `ERROR 1064`, a syntax error in the SQL that `mariadb-binlog` produced. Without `-T` the same flashback works. |

### It works and undoes more than intended

| Situation | What happens |
|---|---|
| `--start-datetime`, with a good change in the same second as the disaster | The good change is undone too. Time is counted in whole seconds; a position is exact. |
| A customer changed a damaged row afterwards, and only the disaster is undone | The later change is overwritten without a warning: the balance of 50.00 goes back to 79.19. |
| An undo from a position to the end of the log, after an earlier flashback | It reverses the earlier flashback as well, and all 1,000 accounts are damaged again. A flashback is written to the binary log like any other change. |

### It works, slowly

| Situation | What happens |
|---|---|
| The table has no primary key | The same 10,000-row disaster takes 6.0 s to undo, against 0.1 s with a primary key. |

### At 3am

1. Stop writes to the damaged tables if you can. Later changes to the same rows are either
   overwritten or make the undo fail.
2. Find the bad transaction with `./fb.py transactions --since '…'`. If it is not in the list,
   the binlog has no row events for it and FLASHBACK cannot undo it: restore a backup.
3. Undo by position. Give `--stop` when good transactions follow, and never let the range
   include an earlier flashback.
4. Verify. Compare with a known-good copy, and check every table that hangs off the damaged
   one with `ON DELETE CASCADE`.
5. If the undo fails or the data is still wrong, restore a backup. The benchmark above says
   what that costs.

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
