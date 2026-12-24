-- Run once in the Supabase SQL editor. Safe to run again.
--
-- The website uses Supabase only for signing in; all data goes through the
-- backend, which checks who is asking. So browsers need no direct access to
-- the tables. Without this, a student could set their own role to "admin"
-- (at sign-up, or by editing their users row) and read everyone's marks.
begin;

revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
-- Tables the backend creates later start closed too.
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;

-- Could be called by anyone with another student's id.
revoke execute on function public.score_to_grade_points(uuid, numeric) from public, anon, authenticated;

-- New accounts are always students; sign-up details are written by the user.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path to 'public'
as $$
begin
    insert into public.users (id, email, full_name, role)
    values (
        new.id,
        new.email,
        coalesce(new.raw_user_meta_data->>'full_name', new.raw_user_meta_data->>'name', ''),
        'student'
    )
    on conflict (id) do update set
        email = excluded.email,
        full_name = excluded.full_name,
        updated_at = timezone('utc'::text, now());
    return new;
end;
$$;

commit;
