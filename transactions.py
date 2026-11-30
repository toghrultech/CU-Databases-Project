"""Find the transactions in MariaDB's binary log that changed rows."""
import re
from dataclasses import dataclass
from datetime import datetime

from container import BINLOG_DIR, binlogs, db

# The header line mariadb-binlog prints for each event in the log, for example:
#   #261130 11:35:53 server id 1  end_log_pos 387 CRC32 0x9c141354 <TAB>GTID 0-1-46 trans
# It captures when the event happened, where it ends in the file, and what type it is.
EVENT_HEADER = re.compile(
    r"#(?P<time>\d{6} [ \d]\d:\d\d:\d\d) server id \d+ +end_log_pos (?P<end>\d+) [^\t]*\t(?P<type>\w+)")


@dataclass
class Transaction:
    file: str        # the binlog file it is in
    start: int       # position of its first event
    time: datetime   # when it ran
    stop: int = 0    # position just after its commit
    rows: int = 0    # how many rows it changed
    sql: str = ""    # the statements that changed them


def list_transactions(since=None):
    """List the transactions in the binary log that changed rows in the shop database.

    mariadb-binlog prints a transaction like this (shortened). The loop below reads
    the five kinds of line marked with an arrow and ignores the rest:

        # at 345                                         <- where the next event starts
        #261130 11:35:53 ... end_log_pos 387 ... GTID    <- a transaction begins
        #Q> UPDATE accounts SET balance = 0              <- the statement that changed the rows
        # Number of rows: 1000                           <- how many rows it changed
        #261130 11:35:53 ... end_log_pos 30664 ... Xid   <- the transaction commits
    """
    transactions = []
    for file in binlogs():
        # decode-rows prints the event headers and leaves the row data out.
        command = ["mariadb-binlog", "--base64-output=decode-rows", "-d", "shop", BINLOG_DIR + file]
        if since:
            command.append("--start-datetime=" + since)

        for line in db(*command).splitlines():
            header = EVENT_HEADER.match(line)

            if line.startswith("# at "):
                position = int(line.removeprefix("# at "))

            elif header and header["type"] == "GTID":
                time = datetime.strptime(header["time"], "%y%m%d %H:%M:%S")
                transaction = Transaction(file, start=position, time=time)
                transactions.append(transaction)

            elif line.startswith("#Q> "):
                transaction.sql += line.removeprefix("#Q> ") + " "

            elif line.startswith("# Number of rows: "):
                transaction.rows += int(line.removeprefix("# Number of rows: "))

            elif header and header["type"] == "Xid":
                transaction.stop = int(header["end"])

    # DDL such as TRUNCATE is in the log too, with no row events. FLASHBACK cannot undo it.
    return [t for t in transactions if t.rows > 0]


def print_transactions(transactions):
    print(f"{'file':<19}{'start':>10}{'stop':>10}  {'time':<19}{'rows':>9}  sql")
    for t in transactions:
        # Applying a flashback is logged too, as the BINLOG statements that carried the rows.
        text = "(rows applied by a flashback)" if t.sql.startswith("BINLOG") else t.sql[:70]
        print(f"{t.file:<19}{t.start:>10}{t.stop:>10}  {t.time}{t.rows:>9}  {text}")
