"""Create a PostgreSQL archive and verify it in an empty Neon database."""

import argparse
from datetime import UTC, datetime
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import NamedTemporaryFile

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict


BACKUP_DIR = Path(__file__).resolve().parents[1] / "backups"
IMAGE = "postgres:18"
CONNECTION_ENV = {
    "host": "PGHOST",
    "port": "PGPORT",
    "user": "PGUSER",
    "password": "PGPASSWORD",
    "dbname": "PGDATABASE",
    "sslmode": "PGSSLMODE",
    "channel_binding": "PGCHANNELBINDING",
}


def neon_connection(branch, database=None):
    command = ["neon", "connection-string", branch]
    if database:
        command.extend(["--database-name", database])
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        raise RuntimeError(f"Neon CLI could not resolve branch {branch!r}. Check its login and project link.")
    connection = conninfo_to_dict(result.stdout.strip())
    if not connection.get("host") or "-pooler" in connection["host"]:
        raise RuntimeError("A direct Neon connection is required.")
    return connection


def postgres_tool(tool, arguments, connection=None, **streams):
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    settings = {
        CONNECTION_ENV[key]: value for key, value in (connection or {}).items() if key in CONNECTION_ENV
    }
    if connection:
        settings["PGCONNECT_TIMEOUT"] = "15"
    env.update(settings)
    client_dir = os.getenv("PG_BIN_DIR")
    executable = shutil.which(str(Path(client_dir) / tool) if client_dir else tool)
    if executable:
        command = [executable]
    elif shutil.which("docker"):
        command = ["docker", "run", "--rm", "-i"]
        for key in settings:
            command.extend(["--env", key])
        command.extend([IMAGE, tool])
    else:
        raise RuntimeError("Install PostgreSQL client tools or start Docker.")
    subprocess.run([*command, *arguments], env=env, check=True, **streams)


def backup():
    connection = neon_connection("production")
    BACKUP_DIR.mkdir(mode=0o700, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    destination = BACKUP_DIR / f"production-{timestamp}.dump"
    with NamedTemporaryFile(dir=BACKUP_DIR, suffix=".partial", delete=False) as temp:
        archive = Path(temp.name)
    try:
        with archive.open("wb") as stream:
            postgres_tool("pg_dump", ["--format=custom"], connection, stdout=stream)
            os.fsync(stream.fileno())
        with archive.open("rb") as stream:
            postgres_tool("pg_restore", ["--list"], stdin=stream, stdout=subprocess.DEVNULL)
        archive.rename(destination)
    finally:
        archive.unlink(missing_ok=True)
    print(destination)


def verify(archive, branch, database):
    target = neon_connection(branch, database)
    protected_hosts = {neon_connection(name)["host"] for name in ("production", "development")}
    if target["host"] in protected_hosts:
        raise RuntimeError("Use a separate Neon branch for restore verification.")
    with psycopg.connect(**target, connect_timeout=15) as connection:
        existing_tables = connection.execute(
            "SELECT 1 FROM pg_tables "
            "WHERE schemaname NOT IN ('pg_catalog', 'information_schema') LIMIT 1",
        ).fetchone()
        if existing_tables:
            raise RuntimeError("The verification database must be empty.")
    with archive.open("rb") as stream:
        postgres_tool(
            "pg_restore",
            ["--dbname", target["dbname"], "--single-transaction", "--no-owner", "--no-privileges"],
            target,
            stdin=stream,
        )
    with psycopg.connect(**target, connect_timeout=15) as connection:
        for table in ("django_migrations", "accounts_user", "tutor_room", "tutor_lesson", "tutor_vocabulary"):
            count = connection.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("public", table)))
            print(f"{table}: {count.fetchone()[0]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("backup", help="Create an archive from the production Neon database")
    restore = commands.add_parser("verify", help="Restore an archive into an empty database on a separate branch")
    restore.add_argument("archive", type=Path)
    restore.add_argument("--branch", required=True)
    restore.add_argument("--database", required=True)
    args = parser.parse_args()
    try:
        if args.command == "backup":
            backup()
        else:
            verify(args.archive, args.branch, args.database)
    except (OSError, RuntimeError, subprocess.CalledProcessError, psycopg.Error) as exc:
        parser.exit(1, f"Backup operation failed: {exc}\n")


if __name__ == "__main__":
    main()
