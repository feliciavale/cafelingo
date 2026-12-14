-- Cafelingo 001: first setup. PostGIS, the cafes table, the "near me" search
-- and read-only access for the app.
-- Run first, in the Supabase SQL Editor. (004 later adds columns and replaces nearby_cafes.)

create extension if not exists postgis with schema extensions;

create table if not exists public.cafes (
  id               text primary key,
  name             text not null,
  category         text,
  basic_category   text,
  category_path    text,
  confidence       real,
  operating_status text,
  lat              double precision not null,
  lng              double precision not null,
  location         extensions.geography(Point, 4326)
                     generated always as (
                       extensions.st_setsrid(extensions.st_makepoint(lng, lat), 4326)::extensions.geography
                     ) stored,
  address          text,
  locality         text,
  website          text,
  instagram        text,
  social           text,
  phone            text,
  brand            text,
  brand_wikidata   text,
  matched_by       text,
  created_at       timestamptz default now()
);

create index if not exists cafes_location_idx on public.cafes using gist (location);

create or replace function public.nearby_cafes(
  user_lat double precision,
  user_lng double precision,
  radius_m integer default 2000,
  max_results integer default 50
)
returns table (
  id text, name text, category text, brand text, address text,
  lat double precision, lng double precision,
  confidence real, instagram text, distance_m double precision
)
language sql stable
set search_path = public, extensions
as $$
  select c.id, c.name, c.category, c.brand, c.address,
         c.lat, c.lng, c.confidence, c.instagram,
         st_distance(c.location, st_makepoint(user_lng, user_lat)::geography) as distance_m
  from cafes c
  where st_dwithin(c.location, st_makepoint(user_lng, user_lat)::geography, radius_m)
  order by distance_m
  limit max_results;
$$;

alter table public.cafes enable row level security;

drop policy if exists "Cafes are readable by everyone" on public.cafes;
create policy "Cafes are readable by everyone"
  on public.cafes for select
  to anon, authenticated
  using (true);

grant select on public.cafes to anon, authenticated;
grant execute on function public.nearby_cafes(double precision, double precision, integer, integer)
  to anon, authenticated;
