#!/usr/bin/env python3
"""Find a bad transaction in MariaDB's binary log, undo it with FLASHBACK, verify the result."""
import argparse
import shlex
import sys
from pathlib import Path

from container import BINLOG_DIR, binlogs, db, sql, sql_file
from transactions import list_transactions, print_transactions


def flashback(options, files, table=None):
    """Reverse the row events that the options select and apply the result.

    mariadb-binlog --flashback turns each INSERT into a DELETE, each DELETE into an INSERT,
    swaps the before and after of each UPDATE, and prints the events last to first.
    table limits it to one table of the shop database.
    """
    command = ["mariadb-binlog", "--flashback", "-d", "shop", *options]
    if table:
        command += ["-T", table]
    # The client needs the same packet limit as the server; see conf/flashback.cnf.
    # On an error it would print the failing statement, which here is megabytes of row data.
    client = "mariadb --max-allowed-packet=1G --skip-print-query-on-error shop"
    pipeline = shlex.join(command + [BINLOG_DIR + file for file in files]) + " | " + client
    print("+", pipeline)
    # pipefail: fail if mariadb-binlog fails, where plain sh only checks the last command.
    db("bash", "-o", "pipefail", "-c", pipeline)


def undo_since(time, table=None):
    """Undo everything from a time ('YYYY-MM-DD HH:MM:SS') to the end of the log."""
    flashback(["--start-datetime=" + time], binlogs(), table)


def undo_from(file, start, stop=None, table=None):
    """Undo everything from a position in a binlog file to the end of the log, or only up to stop."""
    if stop:
        flashback([f"--start-position={start}", f"--stop-position={stop}"], [file], table)
    else:
        files = binlogs()
        later_files = files[files.index(file):]
        flashback([f"--start-position={start}"], later_files, table)


def seed(customers):
    """Empty the shop and fill it with this many customers; see sql/seed.sql."""
    sql(f"SET @n = {customers:d};" + Path("sql/seed.sql").read_text())


def verify(quiet=False):
    """Compare every table with its snapshot. True if nothing differs."""
    rows = sql_file("sql/verify.sql")
    if not quiet:
        print(f"{'table':<12}{'missing':>10}{'unexpected':>12}")
        for table, missing, unexpected in rows:
            print(f"{table:<12}{missing:>10}{unexpected:>12}")
    return all(row[1:] == ["0", "0"] for row in rows)


def drill(disaster):
    """Stage a disaster, roll it back with FLASHBACK, and check the result."""
    print("== 1. snapshot the good data")
    sql_file("sql/snapshot.sql")
    # --start-datetime works in whole seconds, so wait until no earlier write shares this one.
    since = sql("DO SLEEP(1); SELECT NOW()")[0][0]
    print(f"== 2. disaster: sql/disaster_{disaster}.sql")
    sql_file(f"sql/disaster_{disaster}.sql")
    print("== 3. the damage")
    verify()
    print(f"== 4. transactions since {since}")
    print_transactions(list_transactions(since))
    print("== 5. flashback")
    undo_since(since)
    print("== 6. verify")
    print("RECOVERED" if verify() else "NOT FULLY RECOVERED")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot", help="copy the tables as the known-good state")
    commands.add_parser("verify", help="compare the tables with the snapshot")
    p = commands.add_parser("transactions", help="list transactions in the binary log")
    p.add_argument("--since", metavar="'YYYY-MM-DD HH:MM:SS'")
    p = commands.add_parser("undo", help="roll back with FLASHBACK, from --since or from --file and --start")
    p.add_argument("--since", metavar="'YYYY-MM-DD HH:MM:SS'")
    p.add_argument("--file")
    p.add_argument("--start", type=int)
    p.add_argument("--stop", type=int)
    p.add_argument("--table")
    p = commands.add_parser("drill", help="disaster, flashback and verify in one go")
    p.add_argument("disaster", choices=["update", "deploy"])
    args = parser.parse_args()

    if args.command == "snapshot":
        sql_file("sql/snapshot.sql")
    elif args.command == "verify":
        sys.exit(not verify())
    elif args.command == "transactions":
        print_transactions(list_transactions(args.since))
    elif args.command == "undo":
        if args.since:
            undo_since(args.since, args.table)
        else:
            undo_from(args.file, args.start, args.stop, args.table)
    else:
        drill(args.disaster)


if __name__ == "__main__":
    main()
