-- Supabase Postgres table for verified Agentic AI Event Planner profiles
create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  local_user_id integer,
  full_name text not null,
  email text unique not null,
  phone text unique not null,
  organization text default '',
  role text default 'Event Organizer',
  email_verified boolean not null default false,
  phone_verified boolean not null default false,
  account_status text not null default 'Pending Verification',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.profiles enable row level security;

drop policy if exists "Users can view own profile" on public.profiles;
create policy "Users can view own profile"
  on public.profiles for select
  to authenticated
  using ( (select auth.uid()) = id );

drop policy if exists "Users can update own profile" on public.profiles;
create policy "Users can update own profile"
  on public.profiles for update
  to authenticated
  using ( (select auth.uid()) = id )
  with check ( (select auth.uid()) = id );
