"""Provision and verify only the disposable v0.14 PostgreSQL Actions service."""

import argparse
import asyncio
import os
import secrets
import sys
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import psycopg2
from psycopg2 import extensions, sql

from app.demo_business.environment import (
    DATABASE,
    HEAD_REVISION,
    HOST,
    INSTALLATION_ID,
    PORT,
    ROLE,
    DemoIsolationError,
    _demo_engine,
    verify_configuration,
    verify_database,
)
from app.demo_business.seed import _verify_rows

BOOTSTRAP_DB = "agentforge_v014_ci_bootstrap"
BOOTSTRAP_ROLE = "agentforge_v014_ci_admin"
# Fixture for the disposable service only. Never use an existing database credential.
BOOTSTRAP_FIXTURE_PASSWORD = "v014-atomic2-synthetic-service-only"
VECTOR_VERSION = "0.8.7"


def _require_hosted_runner() -> None:
    required = {
        "GITHUB_ACTIONS": "true",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "AGENTFORGE_V014_DEMO": "1",
        "AGENTFORGE_RUN_V014_DEMO_POSTGRES": "1",
        "AGENTFORGE_ENV_FILE": "none",
        "ENVIRONMENT": "local",
        "POSTGRES_HOST": HOST,
        "POSTGRES_PORT": str(PORT),
        "POSTGRES_DB": DATABASE,
        "POSTGRES_USER": ROLE,
    }
    for key, value in required.items():
        if os.environ.get(key) != value:
            raise DemoIsolationError(f"Invalid or missing CI setting: {key}")
    if any(
        os.environ.get(key)
        for key in (
            "DATABASE_URL",
            "DATABASE_URL_SYNC",
            "POSTGRES_URL",
            "PGSERVICE",
            "PGSERVICEFILE",
            "PGHOSTADDR",
            "PGOPTIONS",
            "PGSSLMODE",
            "PGTARGETSESSIONATTRS",
        )
    ):
        raise DemoIsolationError("Database connection overrides are unsupported")


def _runner_env_file() -> Path:
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    output = Path(os.environ["GITHUB_ENV"]).resolve(strict=True)
    if not output.is_file() or not output.is_relative_to(temp):
        raise DemoIsolationError("GITHUB_ENV must be a runner-owned file")
    return output


def _connect(database: str, role: str, password: str):
    return psycopg2.connect(
        dbname=database,
        user=role,
        password=password,
        host=HOST,
        hostaddr=HOST,
        port=PORT,
        connect_timeout=5,
        sslmode="disable",
    )


def _require_database(cursor, database: str, role: str, owner: str) -> None:
    cursor.execute(
        """
        SELECT current_database(), current_user, session_user, pg_get_userbyid(datdba)
        FROM pg_database WHERE datname = current_database()
        """
    )
    if cursor.fetchone() != (database, role, role, owner):
        raise DemoIsolationError("Connected database, login or owner does not match")


def _require_demo_role(cursor) -> None:
    cursor.execute(
        """
        SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls,
               EXISTS (SELECT 1 FROM pg_auth_members WHERE member = pg_roles.oid)
        FROM pg_roles WHERE rolname = %s
        """,
        (ROLE,),
    )
    if cursor.fetchone() != (True, False, False, False, False, False, False):
        raise DemoIsolationError("The demo role has unexpected attributes or memberships")


def _require_vector(cursor) -> None:
    cursor.execute(
        """
        SELECT extension.extversion, namespace.nspname
        FROM pg_extension AS extension JOIN pg_namespace AS namespace
            ON namespace.oid = extension.extnamespace
        WHERE extension.extname = 'vector'
        """
    )
    if cursor.fetchone() != (VECTOR_VERSION, "public"):
        raise DemoIsolationError("Expected vector 0.8.7 in public")


def _verify_migration_connection(password: str) -> None:
    with closing(_connect(DATABASE, ROLE, password)) as connection, connection.cursor() as cursor:
        _require_database(cursor, DATABASE, ROLE, ROLE)
        _require_demo_role(cursor)
        cursor.execute(
            """
            SELECT current_schema(),
                   has_schema_privilege(current_user, 'public', 'USAGE'),
                   has_schema_privilege(current_user, 'public', 'CREATE')
            """
        )
        if cursor.fetchone() != ("public", True, True):
            raise DemoIsolationError("Migration role must use and be able to create in public")
        _require_vector(cursor)


def _provision() -> None:
    if os.environ.get("AGENTFORGE_V014_CI_PROVISION") != "1":
        raise DemoIsolationError("Explicit disposable CI provisioning opt-in is required")
    bootstrap_password = os.environ.get("AGENTFORGE_V014_BOOTSTRAP_PASSWORD")
    if bootstrap_password != BOOTSTRAP_FIXTURE_PASSWORD:
        raise DemoIsolationError("Only the disposable service fixture credential is accepted")
    output = _runner_env_file()

    with closing(_connect(BOOTSTRAP_DB, BOOTSTRAP_ROLE, bootstrap_password)) as connection:
        connection.autocommit = True
        with connection.cursor() as cursor:
            _require_database(cursor, BOOTSTRAP_DB, BOOTSTRAP_ROLE, BOOTSTRAP_ROLE)
            cursor.execute(
                """
                SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s),
                       EXISTS (SELECT 1 FROM pg_database WHERE datname = %s)
                """,
                (ROLE, DATABASE),
            )
            if cursor.fetchone() != (False, False):
                raise DemoIsolationError("The target role or database already exists")
            cursor.execute(
                """
                SELECT EXISTS (
                           SELECT 1 FROM pg_roles WHERE rolname = current_user AND rolsuper
                       ),
                       NOT EXISTS (
                           SELECT 1 FROM pg_roles WHERE rolcanlogin AND rolname <> current_user
                       ),
                       NOT EXISTS (
                           SELECT 1 FROM pg_database
                           WHERE NOT datistemplate AND datname NOT IN ('postgres', %s)
                       ),
                       NOT EXISTS (
                           SELECT 1 FROM pg_class JOIN pg_namespace
                             ON pg_namespace.oid = pg_class.relnamespace
                           WHERE left(nspname, 3) <> 'pg_' AND nspname <> 'information_schema'
                       )
                """,
                (BOOTSTRAP_DB,),
            )
            if cursor.fetchone() != (True, True, True, True):
                raise DemoIsolationError("Expected a fresh PostgreSQL service with a sole admin")
            password = secrets.token_hex(32)
            installation = uuid4()
            print(f"::add-mask::{password}", flush=True)
            verifier = extensions.encrypt_password(
                password, ROLE, scope=connection, algorithm="scram-sha-256"
            )
            cursor.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOREPLICATION NOBYPASSRLS PASSWORD %s"
                ).format(sql.Identifier(ROLE)),
                (verifier,),
            )
            cursor.execute(
                sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0").format(
                    sql.Identifier(DATABASE), sql.Identifier(ROLE)
                )
            )

    with (
        closing(_connect(DATABASE, BOOTSTRAP_ROLE, bootstrap_password)) as connection,
        connection,
        connection.cursor() as cursor,
    ):
        _require_database(cursor, DATABASE, BOOTSTRAP_ROLE, ROLE)
        cursor.execute(
            sql.SQL("COMMENT ON DATABASE {} IS %s").format(sql.Identifier(DATABASE)),
            (f"agentforge-v014-demo:{installation}",),
        )
        cursor.execute("CREATE EXTENSION vector WITH SCHEMA public")
        _require_vector(cursor)
    _verify_migration_connection(password)
    with output.open("a", encoding="utf-8") as env_file:
        env_file.write(f"POSTGRES_PASSWORD={password}\n{INSTALLATION_ID}={installation}\n")
    print("Disposable demo database provisioned with vector 0.8.7 in public")


async def _verify_fresh_migrated_database() -> None:
    verify_configuration(os.environ)
    _verify_migration_connection(os.environ["POSTGRES_PASSWORD"])
    async with _demo_engine() as (engine, ownership), engine.begin() as connection:
        if await verify_database(connection, ownership):
            raise DemoIsolationError("The lifecycle suite requires an uninitialized demo schema")
        await _verify_rows(connection, installed=False)
    print(f"Dedicated database verified at {HEAD_REVISION}; platform business tables are empty")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("provision", "verify-migrated"))
    args = parser.parse_args()
    try:
        _require_hosted_runner()
        if args.phase == "provision":
            _provision()
        else:
            asyncio.run(_verify_fresh_migrated_database())
    except DemoIsolationError as exc:
        print(f"{args.phase} rejected: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # Driver exceptions can include connection or SQL details.
        print(f"{args.phase} failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
