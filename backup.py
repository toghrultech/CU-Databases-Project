"""Take and restore the two kinds of backup that FLASHBACK is measured against."""
from container import compose, db

DUMP = "/backup/shop.sql"
PHYSICAL = "/backup/physical"
LOG = "/backup/mariadb-backup.log"   # mariadb-backup is chatty; its output goes here


def take_backups():
    """Back up the current data twice: as a logical dump and as a physical copy."""
    # Logical: the shop database written out as SQL statements.
    db("bash", "-c", f"mariadb-dump --single-transaction shop > {DUMP}")

    # Physical: the server's data files, copied while it runs.
    # --prepare then applies the changes made during the copy, so the files are consistent.
    db("bash", "-c", f"rm -rf {PHYSICAL}")
    db("bash", "-c", f"mariadb-backup --backup --target-dir={PHYSICAL} 2> {LOG}")
    db("bash", "-c", f"mariadb-backup --prepare --target-dir={PHYSICAL} 2>> {LOG}")


def restore_dump():
    """Replay the dump, which drops, recreates and refills all four tables."""
    # sql_log_bin = 0 keeps the restore out of the binary log, the fastest way to do it.
    db("bash", "-c", f"mariadb --init-command='SET sql_log_bin = 0' shop < {DUMP}")


def restore_physical():
    """Replace the server's data files with the physical backup.

    The server cannot run while its files are swapped, so this stops it, copies the
    backup into the data directory from a second container, and starts it again.
    """
    compose("stop", "db")
    compose("run", "--rm", "--no-deps", "-T", "db", "bash", "-c",
            "rm -rf /var/lib/mysql/* && "
            # The image keeps a hidden health-check file in the directory, hence --force.
            f"mariadb-backup --copy-back --force-non-empty-directories --target-dir={PHYSICAL} 2>> {LOG} && "
            "chown -R mysql:mysql /var/lib/mysql")
    compose("start", "db")
    db("bash", "-c", "until mariadb -e 'SELECT 1' 2> /dev/null; do sleep 0.1; done")
