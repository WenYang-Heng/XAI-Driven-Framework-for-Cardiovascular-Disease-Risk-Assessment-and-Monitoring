begin;

-- A signup preference is an application only. The API continues to authorize
-- clinicians exclusively from the Supabase Auth administrator-controlled role.
create schema if not exists cardioxai_access;
revoke all on schema cardioxai_access from public, anon, authenticated;

create table public.domain_expert_applications (
    user_id uuid primary key references auth.users(id) on delete cascade,
    full_name text not null,
    email text not null,
    status text not null default 'pending' check (status in ('pending', 'approved', 'rejected')),
    requested_at timestamptz not null default now(),
    reviewed_at timestamptz,
    reviewed_by uuid references auth.users(id) on delete set null,
    check ((status = 'pending') = (reviewed_at is null))
);
create index domain_expert_applications_queue on public.domain_expert_applications(status, requested_at);
create index domain_expert_applications_reviewer on public.domain_expert_applications(reviewed_by);

alter table public.domain_expert_applications enable row level security;
revoke all on public.domain_expert_applications from public, anon, authenticated;
grant select (user_id, full_name, email, status, requested_at, reviewed_at)
    on public.domain_expert_applications to authenticated;
grant update (status) on public.domain_expert_applications to authenticated;

-- An Auth insert has no end-user JWT yet. This trigger only creates a pending
-- row for the newly inserted Auth ID. It cannot choose an identity or a role.
create function cardioxai_access.capture_application()
returns trigger language plpgsql security definer set search_path = '' as $$
begin
    insert into public.domain_expert_applications(user_id, full_name, email)
    values (new.id, left(trim(coalesce(new.raw_user_meta_data->>'full_name', '')), 160), new.email);
    return new;
end;
$$;
revoke all on function cardioxai_access.capture_application() from public, anon, authenticated;
create trigger capture_domain_expert_application
    after insert on auth.users
    for each row when (
        new.raw_user_meta_data->>'requested_role' = 'DOMAIN_EXPERT'
        and coalesce(new.raw_app_meta_data->>'role', 'GENERAL_USER') = 'GENERAL_USER'
        and new.email is not null and not coalesce(new.is_anonymous, false)
    ) execute function cardioxai_access.capture_application();

-- Read the current role, not a client-editable profile or a stale JWT claim.
create function cardioxai_access.is_admin()
returns boolean language sql stable security definer set search_path = '' as $$
    select exists (
        select 1 from auth.users
        where id = auth.uid() and raw_app_meta_data->>'role' = 'ADMIN'
          and deleted_at is null and not coalesce(is_anonymous, false)
          and (banned_until is null or banned_until <= now())
    )
$$;
revoke all on function cardioxai_access.is_admin() from public, anon, authenticated;
grant execute on function cardioxai_access.is_admin() to authenticated;

create policy read_own_application_or_admin on public.domain_expert_applications
    for select to authenticated
    using (user_id = (select auth.uid()) or (select cardioxai_access.is_admin()));
create policy admin_decides_pending_application on public.domain_expert_applications
    for update to authenticated
    using (status = 'pending' and user_id <> (select auth.uid()) and (select cardioxai_access.is_admin()))
    with check (status in ('approved', 'rejected') and user_id <> (select auth.uid()) and (select cardioxai_access.is_admin()));

-- One row lock and transaction cover the decision, Auth role, profile and audit.
-- A second decision cannot overwrite one another administrator already made.
create function cardioxai_access.apply_decision()
returns trigger language plpgsql security definer set search_path = '' as $$
declare
    reviewer uuid := auth.uid();
begin
    if reviewer is null or reviewer = old.user_id or not cardioxai_access.is_admin() then
        raise insufficient_privilege using message = 'Only an administrator can review another account';
    end if;
    if old.status <> 'pending' or new.status is null or new.status not in ('approved', 'rejected') then
        raise exception 'A pending application is required';
    end if;
    if new.status = 'approved' then
        update auth.users
           set raw_app_meta_data = jsonb_set(coalesce(raw_app_meta_data, '{}'::jsonb),
                                              '{role}', '"DOMAIN_EXPERT"'::jsonb),
               updated_at = now()
         where id = old.user_id and email = old.email
           and deleted_at is null and not coalesce(is_anonymous, false)
           and (banned_until is null or banned_until <= now())
           and coalesce(raw_app_meta_data->>'role', 'GENERAL_USER') = 'GENERAL_USER';
        if not found then
            raise exception 'Applicant identity or role changed. Check the account before proceeding.';
        end if;
        update public.user_profiles set role = 'DOMAIN_EXPERT', updated_at = now() where user_id = old.user_id;
    end if;
    new.reviewed_by := reviewer;
    new.reviewed_at := now();
    insert into public.activity_logs(user_id, action, entity_type, entity_id)
    values ((select user_id from public.user_profiles where user_id = reviewer),
            'Domain Expert application ' || new.status, 'domain_expert_application', old.user_id);
    return new;
end;
$$;
revoke all on function cardioxai_access.apply_decision() from public, anon, authenticated;
create trigger review_domain_expert_application
    before update of status on public.domain_expert_applications
    for each row execute function cardioxai_access.apply_decision();

commit;
