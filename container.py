"""Run commands and SQL inside the MariaDB container."""
import subprocess

BINLOG_DIR = "/var/lib/mysql/"


def compose(*arguments, stdin=None):
    """Run a docker compose command and return what it prints."""
    return subprocess.run(["docker", "compose", "--progress", "quiet", *arguments],
                          input=stdin, stdout=subprocess.PIPE, text=True, check=True).stdout


def db(*command, stdin=None):
    """Run a command inside the MariaDB container and return what it prints."""
    return compose("exec", "-T", "db", *command, stdin=stdin)


def sql(text):
    """Run SQL in the shop database and return the result rows."""
    return [line.split("\t") for line in db("mariadb", "shop", "-N", stdin=text).splitlines()]


def sql_file(path):
    return sql(open(path).read())


def binlogs():
    """Names of the server's binlog files, oldest first, e.g. mariadb-bin.000001."""
    # Each row is (file name, file size); row[0] keeps the name.
    return [row[0] for row in sql("SHOW BINARY LOGS")]


def binlog_position():
    """Where the binary log ends right now, as (file name, position)."""
    file, position = sql("SHOW BINLOG STATUS")[0][:2]
    return file, int(position)
