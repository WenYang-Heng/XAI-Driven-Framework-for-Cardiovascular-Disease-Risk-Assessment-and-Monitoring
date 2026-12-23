# Test accounts

Accounts in the CardioXAI Supabase project, for testing and demos.
**Passwords are not stored in this repo.** They are in `C:\Users\wyhen\Documents\CardioXAI-test-accounts.txt` on the owner's machine. Never commit or share that file.

## Dedicated test accounts

Created 2026-12-12 with the Supabase admin API. Email is pre-confirmed. The `.test` domain cannot receive mail, so password-reset emails do not work for these accounts: reset them as described below.

| Role | Email | Opens | Profile role |
|---|---|---|---|
| Patient / general user | `test.patient@cardioxai.test` | Patient workspace (`/me`) | `GENERAL_USER` |
| Clinician | `test.clinician@cardioxai.test` | Clinician workspace (`/home`) | `DOMAIN_EXPERT` |
| Admin | `test.admin@cardioxai.test` | Admin monitoring (`/admin`) | `ADMIN` |

Each account has `app_metadata.role` set and a matching `public.user_profiles` row. Verified 2026-12-12: each logs in with its password and `server-api` resolves the expected role.

## Other accounts in the project

| Email | Role (`app_metadata.role`) | Notes |
|---|---|---|
| `wenyang2@gmail.com` | `DOMAIN_EXPERT` | Set 2026-12-12 (was missing after the switch to `app_metadata`) |
| `test@gmail.com` | `DOMAIN_EXPERT` | Set 2026-12-12 |
| `wenyang@gmail.com` | none → general user | Profile role renamed `PATIENT` → `GENERAL_USER` 2026-12-12 |
| `wytest@gmail.com` | none → general user | Same |
| `test123@gmail.com` | none → general user | Same |

## How roles work

- The workspace a user sees, and what `server-api` allows, comes from **`app_metadata.role`** in Supabase Auth: `DOMAIN_EXPERT`, `ADMIN`, or anything else / missing = general user. Users cannot change `app_metadata` themselves.
- `public.user_profiles.role` is a display copy (`ADMIN`, `DOMAIN_EXPERT`, `GENERAL_USER`); keep it in step.
- A role change applies at the user's next sign-in.

## Common tasks

Set or change a role (Supabase SQL editor):

```sql
update auth.users
set raw_app_meta_data = coalesce(raw_app_meta_data, '{}'::jsonb) || '{"role": "DOMAIN_EXPERT"}'::jsonb
where email = 'someone@example.com';

update public.user_profiles set role = 'DOMAIN_EXPERT'
where user_id = (select id from auth.users where email = 'someone@example.com');
```

Reset a test account's password: Supabase dashboard → Authentication → Users → the account → "Reset password" does not work for `.test` addresses, so use "Update user" / set a new password there, then update the local passwords file.

Remove a test account: Authentication → Users → Delete user. Deleting also removes its `user_profiles` row, assessments, action plans, reminders and simulations (they cascade on `auth.users`); a patient case linked to the account keeps existing with the link cleared.

## Log

| Date | Change |
|---|---|
| 2026-12-12 | Created the three test accounts; set `DOMAIN_EXPERT` on `wenyang2@gmail.com` and `test@gmail.com`; renamed 3 `PATIENT` profiles to `GENERAL_USER` (migration 004). |
