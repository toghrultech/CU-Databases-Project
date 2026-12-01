#!/usr/bin/env python3
"""Experiments on the limits of FLASHBACK.

Each experiment fills a fresh shop, snapshots it, breaks it in one particular way, runs a
flashback, and then shows two things: whether the flashback command reported success, and
what verify finds in the data. `make limits` saves the output to results/limits.txt.
"""
import subprocess
import time

from container import binlog_position, binlogs, sql, sql_file
from fb import flashback, seed, verify

DISASTER = "UPDATE accounts SET balance = 0"
ACCOUNT_1 = "SELECT * FROM accounts WHERE customer_id = 1"


def start(title, customers=1_000):
    print(f"\n=== {title}")
    seed(customers)
    sql_file("sql/snapshot.sql")


def try_flashback(options, files, table=None):
    """Run a flashback and print whether the command reported success."""
    try:
        flashback(options, files, table)
        print("flashback: exit status 0")
    except subprocess.CalledProcessError as error:
        print(f"flashback: FAILED, exit status {error.returncode}")


def show(query):
    print(query)
    for row in sql(query):
        print("   ", *row)


# --- The binary log does not hold what a flashback needs -------------------------------

def nothing_to_reverse(title, statements, evidence):
    """Make a change the binary log cannot reverse, then flash back from just before it."""
    start(title)
    file, position = binlog_position()
    sql(statements)
    try_flashback([f"--start-position={position}"], [file])
    verify()
    show(evidence)


def binlog_expired():
    """The binlog file that holds the disaster is deleted by the retention setting."""
    start("the binlog file has expired (binlog_expire_logs_seconds)")
    since = sql("DO SLEEP(1); SELECT NOW()")[0][0]
    sql(DISASTER)
    # Close the file, let it grow older than a one-second retention, and rotate again:
    # the server deletes expired files when it rotates.
    sql("FLUSH BINARY LOGS; SET GLOBAL binlog_expire_logs_seconds = 1; DO SLEEP(2);"
        "FLUSH BINARY LOGS; SET GLOBAL binlog_expire_logs_seconds = 0")
    try_flashback(["--start-datetime=" + since], binlogs())   # every file that is left
    verify()


def packet_too_small():
    """The reversed statement is bigger than the server's max_allowed_packet."""
    start("max_allowed_packet is smaller than the reversed statement")
    file, position = binlog_position()
    sql(DISASTER)
    # 16 KB against a 1,000-row statement stands in for the 16 MB default against
    # a 1,000,000-row statement, which is 41 MB.
    sql("SET GLOBAL max_allowed_packet = 16384")
    try_flashback([f"--start-position={position}"], [file])
    sql("SET GLOBAL max_allowed_packet = 1073741824")
    verify()


# --- The flashback runs, and undoes more or less than intended -------------------------

def same_second():
    """--start-datetime counts in whole seconds, so it cannot split two changes in one second."""
    start("a good change and the disaster in the same second, undone by time")
    since = sql("DO SLEEP(1); SELECT NOW();"
                "UPDATE accounts SET balance = balance + 5 WHERE customer_id = 1;"   # good
                "UPDATE accounts SET balance = 0 WHERE customer_id > 1")[0][0]      # disaster
    try_flashback(["--start-datetime=" + since], binlogs())
    print("the snapshot predates the good change, so 0 differences means it was undone too:")
    verify()


def later_change_to_a_damaged_row():
    """Undo only the disaster after a customer has changed one of the damaged rows."""
    start("a later change to a damaged row, then undo only the disaster")
    file, before = binlog_position()
    sql(DISASTER)
    file, after = binlog_position()
    sql("UPDATE accounts SET balance = 50 WHERE customer_id = 1")
    show(ACCOUNT_1)
    try_flashback([f"--start-position={before}", f"--stop-position={after}"], [file])
    show(ACCOUNT_1)


def later_delete_of_a_damaged_row():
    """Undo only the disaster after one of the damaged rows has been deleted."""
    start("a later delete of a damaged row, then undo only the disaster")
    file, before = binlog_position()
    sql(DISASTER)
    file, after = binlog_position()
    sql("DELETE FROM accounts WHERE customer_id = 1")
    try_flashback([f"--start-position={before}", f"--stop-position={after}"], [file])
    verify()


def flashback_of_a_flashback():
    """A flashback is written to the binary log, so a later open-ended undo reverses it too."""
    start("an open-ended undo after an earlier flashback")
    file, before = binlog_position()
    sql(DISASTER)
    file, after = binlog_position()
    sql("UPDATE orders SET total = 1 WHERE id = 1")   # a second, smaller mistake
    print("first undo: only the disaster")
    try_flashback([f"--start-position={before}", f"--stop-position={after}"], [file])
    verify()
    print("second undo: the smaller mistake, from its position to the end of the log")
    try_flashback([f"--start-position={after}"], [file])
    verify()


def one_table_of_a_two_table_statement():
    """A trigger makes one UPDATE write to two tables; -T then asks for only one of them."""
    start("-T on a statement that wrote to two tables")
    sql("CREATE TABLE audit (customer_id INT, old_balance DECIMAL(12,2), new_balance DECIMAL(12,2));"
        "CREATE TRIGGER accounts_audit AFTER UPDATE ON accounts FOR EACH ROW"
        "  INSERT INTO audit VALUES (OLD.customer_id, OLD.balance, NEW.balance)")
    file, position = binlog_position()
    sql(DISASTER)
    show("SELECT COUNT(*) FROM audit")
    print("with -T accounts")
    try_flashback([f"--start-position={position}"], [file], table="accounts")
    verify()
    print("without -T")
    try_flashback([f"--start-position={position}"], [file])
    verify()
    show("SELECT COUNT(*) FROM audit")
    sql("DROP TRIGGER accounts_audit; DROP TABLE audit")


def no_primary_key():
    """The same 10,000-row disaster on a table with a primary key and on a copy without one."""
    start("a table without a primary key", customers=10_000)
    sql("CREATE TABLE ledger AS SELECT * FROM accounts")   # the copy has no keys at all
    for table in ["accounts", "ledger"]:
        file, position = binlog_position()
        sql(f"UPDATE {table} SET balance = 0")
        started = time.perf_counter()
        try_flashback([f"--start-position={position}"], [file])
        print(f"{table}: {time.perf_counter() - started:.1f} s")
        show(f"SELECT COUNT(*) FROM {table} WHERE balance = 0")
    sql("DROP TABLE ledger")


def main():
    nothing_to_reverse("the change was never written to the binary log (sql_log_bin = 0)",
                       "SET SESSION sql_log_bin = 0;" + DISASTER, ACCOUNT_1)
    nothing_to_reverse("binlog_format = STATEMENT",
                       "SET SESSION binlog_format = 'STATEMENT';" + DISASTER, ACCOUNT_1)
    nothing_to_reverse("binlog_row_image = MINIMAL, an UPDATE",
                       "SET SESSION binlog_row_image = 'MINIMAL';" + DISASTER, ACCOUNT_1)
    nothing_to_reverse("binlog_row_image = MINIMAL, a DELETE",
                       "SET SESSION binlog_row_image = 'MINIMAL'; DELETE FROM accounts", ACCOUNT_1)
    nothing_to_reverse("DDL: TRUNCATE",
                       "TRUNCATE order_items", "SELECT COUNT(*) FROM order_items")
    binlog_expired()
    packet_too_small()
    same_second()
    later_change_to_a_damaged_row()
    later_delete_of_a_damaged_row()
    flashback_of_a_flashback()
    one_table_of_a_two_table_statement()
    no_primary_key()


if __name__ == "__main__":
    main()
