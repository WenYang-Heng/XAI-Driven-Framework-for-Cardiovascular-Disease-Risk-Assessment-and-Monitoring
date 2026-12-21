"""Database-level checks for the authenticated Supabase Data API, using CI's disposable Auth stub."""
import os
from contextlib import closing, contextmanager
from uuid import uuid4

import psycopg2
from psycopg2.extras import Json
import pytest


@pytest.fixture
def db():
    url = os.getenv("CARDIOXAI_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires disposable Postgres")
    settings = psycopg2.extensions.parse_dsn(url)
    assert settings["host"] == "127.0.0.1" and settings["dbname"] == "cardioxai_ci"
    with closing(psycopg2.connect(url)) as conn, conn.cursor() as cur:
        yield cur
        conn.rollback()


def register(db, request=None, role=None):
    user_id = str(uuid4())
    db.execute("""
        insert into auth.users(id, email, raw_user_meta_data, raw_app_meta_data)
        values (%s, %s, %s, %s)
    """, (user_id, f"{user_id}@example.invalid",
          Json({"full_name": "Demo", "requested_role": request, "role": "ADMIN"}),
          Json({"provider": "email", **({"role": role} if role else {})})))
    db.execute("insert into public.user_profiles(user_id, role) values (%s,%s)", (user_id, role or "GENERAL_USER"))
    return user_id


@contextmanager
def as_user(db, user_id):
    db.execute("savepoint session_test")
    db.execute("set local role authenticated" if user_id else "set local role anon")
    db.execute("select set_config('request.jwt.claim.sub', %s, true)", (user_id or "",))
    try:
        yield
    except Exception:
        db.execute("rollback to session_test")
        raise
    finally:
        db.execute("reset role")
        db.execute("release session_test")


def decide(db, target, decision):
    db.execute("""
        update public.domain_expert_applications set status=%s
        where user_id=%s and status='pending' returning status
    """, (decision, target))
    return db.fetchone()


def test_registration_captures_only_expert_intent_and_isolates_applicants(db):
    ordinary = register(db)
    other = register(db, "ADMIN")
    applicant = register(db, "DOMAIN_EXPERT")
    another = register(db, "DOMAIN_EXPERT")
    with as_user(db, applicant):
        db.execute("select user_id, full_name, status, reviewed_at from public.domain_expert_applications")
        assert db.fetchall() == [(applicant, "Demo", "pending", None)]
        assert decide(db, applicant, "approved") is None
        assert decide(db, another, "rejected") is None
    for user_id in (ordinary, other, register(db, role="DOMAIN_EXPERT")):
        with as_user(db, user_id):
            db.execute("select user_id from public.domain_expert_applications")
            assert db.fetchall() == []
            assert decide(db, applicant, "approved") is None
    db.execute("select raw_app_meta_data from auth.users where id=%s", (applicant,))
    assert db.fetchone()[0] == {"provider": "email"}


@pytest.mark.parametrize("statement", [
    "insert into public.domain_expert_applications(user_id, full_name, email) values (auth.uid(),'A','B')",
    "update public.domain_expert_applications set email='other@example.invalid'",
    "update public.domain_expert_applications set reviewed_by=auth.uid()",
    "delete from public.domain_expert_applications",
])
def test_direct_mutations_are_blocked_even_for_app_admin(db, statement):
    admin = register(db, role="ADMIN")
    with pytest.raises(psycopg2.errors.InsufficientPrivilege), as_user(db, admin):
        db.execute(statement)


def test_anonymous_cannot_read_applications(db):
    with pytest.raises(psycopg2.errors.InsufficientPrivilege), as_user(db, None):
        db.execute("select status from public.domain_expert_applications")


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_admin_decision_is_final_and_audited(db, decision):
    admin = register(db, role="ADMIN")
    second_admin = register(db, role="ADMIN")
    applicant = register(db, "DOMAIN_EXPERT")
    with as_user(db, admin):
        db.execute("select email,status from public.domain_expert_applications where user_id=%s", (applicant,))
        assert db.fetchone() == (f"{applicant}@example.invalid", "pending")
        assert decide(db, applicant, decision) == (decision,)
    with as_user(db, second_admin):
        assert decide(db, applicant, "approved" if decision == "rejected" else "rejected") is None
        db.execute("update public.domain_expert_applications set status='pending' where user_id=%s", (applicant,))
        assert db.rowcount == 0
    with as_user(db, applicant):
        db.execute("select status,reviewed_at is not null from public.domain_expert_applications")
        assert db.fetchone() == (decision, True)
    db.execute("""
        select u.raw_app_meta_data,p.role,a.reviewed_by
        from auth.users u join public.user_profiles p on p.user_id=u.id
        join public.domain_expert_applications a on a.user_id=u.id where u.id=%s
    """, (applicant,))
    metadata, profile_role, reviewer = db.fetchone()
    expected = "DOMAIN_EXPERT" if decision == "approved" else "GENERAL_USER"
    assert metadata.get("role", "GENERAL_USER") == profile_role == expected
    assert metadata["provider"] == "email" and reviewer == admin
    db.execute("select user_id,action from public.activity_logs where entity_id=%s", (applicant,))
    assert db.fetchall() == [(admin, f"Domain Expert application {decision}")]
    db.execute("select id from cardioxai_backend.clinician_directory where id=%s", (applicant,))
    assert db.fetchone() == ((applicant,) if decision == "approved" else None)


def test_changed_identity_cannot_be_approved_and_revoked_admin_cannot_review(db):
    admin = register(db, role="ADMIN")
    applicant = register(db, "DOMAIN_EXPERT")
    db.execute("update auth.users set email='changed@example.invalid' where id=%s", (applicant,))
    with pytest.raises(psycopg2.errors.RaiseException, match="identity or role"), as_user(db, admin):
        decide(db, applicant, "approved")
    db.execute("update auth.users set raw_app_meta_data='{}' where id=%s", (admin,))
    with as_user(db, admin):
        assert decide(db, applicant, "rejected") is None
    db.execute("select status, reviewed_by from public.domain_expert_applications where user_id=%s", (applicant,))
    assert db.fetchone() == ("pending", None)
