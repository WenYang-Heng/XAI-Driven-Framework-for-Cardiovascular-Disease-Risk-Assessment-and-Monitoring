"""Prepare the empty, disposable PostgreSQL service used by GitHub Actions."""
import os
from contextlib import closing
from pathlib import Path

import psycopg2
from psycopg2.extensions import parse_dsn


def main():
    url = os.environ["CARDIOXAI_TEST_DATABASE_URL"]
    settings = parse_dsn(url)
    # Some appointment tests truncate tables. Never run them on hosted data.
    if settings["host"] != "127.0.0.1" or settings["dbname"] != "cardioxai_ci":
        raise ValueError("Expected a disposable cardioxai_ci database on loopback")
    migrations = Path(__file__).resolve().parents[2] / "supabase" / "migrations"
    with closing(psycopg2.connect(url)) as connection:
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM pg_tables WHERE schemaname IN ('public', 'auth')")
            if cursor.fetchone()[0]:
                raise ValueError("CI database must start empty")
            cursor.execute("""
                CREATE SCHEMA auth;
                CREATE SCHEMA extensions;
                CREATE ROLE anon NOLOGIN;
                CREATE ROLE authenticated NOLOGIN;
                GRANT USAGE ON SCHEMA auth TO authenticated;
                CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
                    SELECT nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
                $$;
                CREATE TABLE auth.users (
                    id uuid PRIMARY KEY,
                    email text,
                    raw_user_meta_data jsonb,
                    raw_app_meta_data jsonb,
                    is_anonymous boolean DEFAULT false,
                    deleted_at timestamptz,
                    banned_until timestamptz,
                    updated_at timestamptz DEFAULT now(),
                    created_at timestamptz DEFAULT now()
                );
                CREATE SCHEMA cardioxai_backend;
                CREATE VIEW cardioxai_backend.clinician_directory WITH (security_barrier = true) AS
                    SELECT id, created_at FROM auth.users
                    WHERE raw_app_meta_data ->> 'role' = 'DOMAIN_EXPERT';
                SET search_path = public, extensions;
            """)
            for path in sorted(migrations.glob("*.sql")):
                print(f"Applying {path.name}", flush=True)
                sql = path.read_text(encoding="utf-8")
                if path.name == "015_patient_engagement.sql":
                    # Standard Postgres lacks Supabase Vault, pg_net and pg_cron.
                    sql, marker, _ = sql.partition("-- Scheduled reminder emails through Supabase Cron")
                    if not marker:
                        raise ValueError("Check the Supabase-only section of migration 015")
                cursor.execute(sql)


if __name__ == "__main__":
    main()
