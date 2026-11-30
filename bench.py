#!/usr/bin/env python3
"""Time three ways of recovering from a bad UPDATE: FLASHBACK, a dump restore, a physical restore.

Every measurement is written to results/benchmark.csv. report.py turns that into a table and charts.
"""
import csv
import time
from pathlib import Path

from backup import restore_dump, restore_physical, take_backups
from container import sql, sql_file
from fb import flashback, verify

RUNS = 5
METHODS = ["flashback", "dump restore", "physical restore"]
# Each scenario is (customers in the shop, account rows the bad UPDATE hits).
SCENARIOS = [
    # the whole accounts table, in shops of three sizes
    (10_000, 10_000), (100_000, 100_000), (1_000_000, 1_000_000),
    # part of the accounts table, in a shop of one size
    (100_000, 100), (100_000, 1_000), (100_000, 10_000),
]
RESULTS = Path("results/benchmark.csv")


def timed_recovery(method, damaged):
    """Damage the accounts table, recover with one method, and return the seconds it took."""
    # The binlog position just before the disaster: the point FLASHBACK goes back to.
    file, position = sql("SHOW BINLOG STATUS")[0][:2]
    sql(f"UPDATE accounts SET balance = 0 WHERE customer_id <= {damaged:d}")

    started = time.perf_counter()
    if method == "flashback":
        flashback([f"--start-position={position}"], [file])
    elif method == "dump restore":
        restore_dump()
    else:
        restore_physical()
    seconds = time.perf_counter() - started

    if not verify(quiet=True):
        raise SystemExit(f"{method} did not bring the data back")
    return seconds


def main():
    RESULTS.parent.mkdir(exist_ok=True)
    with RESULTS.open("w", newline="") as file:
        results = csv.writer(file)
        results.writerow(["customers", "damaged_rows", "method", "run", "seconds"])

        for customers, damaged in SCENARIOS:
            sql(f"SET @n = {customers:d};" + Path("sql/seed.sql").read_text())
            sql_file("sql/snapshot.sql")
            take_backups()

            # The methods take turns within each run, so drift on the machine hits all three alike.
            for run in range(1, RUNS + 1):
                for method in METHODS:
                    seconds = timed_recovery(method, damaged)
                    results.writerow([customers, damaged, method, run, f"{seconds:.3f}"])
                    file.flush()
                    print(f"{customers:>9,} customers {damaged:>9,} damaged  run {run}  {method:<17}{seconds:7.2f} s")


if __name__ == "__main__":
    main()
