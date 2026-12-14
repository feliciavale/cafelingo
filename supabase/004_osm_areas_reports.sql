-- Cafelingo 004: OpenStreetMap cross-check, own area search, and location reports.
-- Run once in the Supabase SQL Editor. Safe to run again.

create extension if not exists pg_trgm with schema extensions;

-- 1. Extra cafe columns for the OpenStreetMap cross-check -------------------------
alter table public.cafes add column if not exists source     text not null default 'overture'; -- 'overture' or 'osm'
alter table public.cafes add column if not exists verified   boolean not null default false;   -- also found in OpenStreetMap
alter table public.cafes add column if not exists osm_id     text;                             -- e.g. 'N123', 'W456'
alter table public.cafes add column if not exists pin_source text not null default 'overture'; -- where lat/lng came from

-- 2. Areas: kelurahan, kecamatan, cities, neighbourhoods and housing estates -----
create table if not exists public.areas (
  id         text primary key,          -- OpenStreetMap id, e.g. 'R5802231'
  name       text not null,
  base_name  text not null,             -- name without Utara/Selatan/Barat/Timur/Tengah
  kind       text not null check (kind in ('city', 'district', 'village', 'neighbourhood', 'housing')),
  parent     text,                      -- e.g. 'Grogol Petamburan, Jakarta Barat'
  lat        double precision not null,
  lng        double precision not null,
  shape      extensions.geometry(MultiPolygon, 4326)  -- null for neighbourhoods that are only a point
);

create index if not exists areas_shape_idx on public.areas using gist (shape);
create index if not exists areas_name_trgm_idx on public.areas using gin (lower(name) extensions.gin_trgm_ops);
create index if not exists areas_base_trgm_idx on public.areas using gin (lower(base_name) extensions.gin_trgm_ops);

alter table public.areas enable row level security;
drop policy if exists "Areas are readable by everyone" on public.areas;
create policy "Areas are readable by everyone" on public.areas for select to anon, authenticated using (true);
grant select on public.areas to anon, authenticated;

-- 3. Area search, tolerant of typos ("alam sutra" finds "Alam Sutera") -----------
create or replace function public.search_areas(q text, max_results integer default 12)
returns table (
  id text, name text, base_name text, kind text, parent text,
  lat double precision, lng double precision, has_shape boolean, score real
)
language sql stable
set search_path = public, extensions
as $$
  with scored as (
    select a.*,
           greatest(
             similarity(lower(a.name), lower(trim(q))),
             word_similarity(lower(trim(q)), lower(a.name)),
             similarity(lower(a.base_name), lower(trim(q)))
           )
           -- exact and starts-with matches first
           + case when lower(a.name) = lower(trim(q)) or lower(a.base_name) = lower(trim(q)) then 1
                  when lower(a.name) like lower(trim(q)) || '%' then 0.5
                  else 0 end
           -- bigger, better known areas before tiny housing clusters
           + case a.kind when 'district' then 0.15 when 'village' then 0.12 when 'city' then 0.1
                         when 'neighbourhood' then 0.08 else 0 end
           as score
    from areas a
    where length(trim(q)) >= 2
      and (lower(a.name) like '%' || lower(trim(q)) || '%'
           or lower(trim(q)) <% lower(a.name)
           or lower(a.base_name) % lower(trim(q)))
  )
  select s.id, s.name, s.base_name, s.kind, s.parent, s.lat, s.lng,
         s.shape is not null, s.score::real
  from scored s
  order by s.score desc, s.name
  limit max_results;
$$;

-- All parts that share a base name, so "Tanjung Duren" can cover Utara + Selatan
create or replace function public.area_parts(base text, part_kind text)
returns table (id text, name text, parent text, lat double precision, lng double precision)
language sql stable
set search_path = public, extensions
as $$
  select a.id, a.name, a.parent, a.lat, a.lng
  from areas a
  where lower(a.base_name) = lower(base) and a.kind = part_kind and a.shape is not null
  order by a.name;
$$;

-- Outline of one or more areas, merged into one shape (as GeoJSON)
create or replace function public.area_outline(area_ids text[])
returns text
language sql stable
set search_path = public, extensions
as $$
  select st_asgeojson(st_multi(st_union(a.shape)), 6)
  from areas a
  where a.id = any(area_ids) and a.shape is not null;
$$;

-- Cafes inside one or more stored areas, nearest to a point first
create or replace function public.cafes_in_areas(
  area_ids text[],
  center_lat double precision,
  center_lng double precision,
  max_results integer default 300
)
returns table (
  id text, name text, category text, brand text, address text,
  lat double precision, lng double precision,
  confidence real, instagram text, verified boolean, source text,
  distance_m double precision, total_count bigint
)
language sql stable
set search_path = public, extensions
as $$
  with area as (
    select st_union(a.shape) as g from areas a where a.id = any(area_ids) and a.shape is not null
  )
  select c.id, c.name, c.category, c.brand, c.address,
         c.lat, c.lng, c.confidence, c.instagram, c.verified, c.source,
         st_distance(c.location, st_makepoint(center_lng, center_lat)::geography) as distance_m,
         count(*) over () as total_count
  from cafes c, area
  where area.g is not null and st_intersects(area.g, c.location::geometry)
  order by distance_m
  limit max_results;
$$;

-- Radius search, now also returning verified and source
drop function if exists public.nearby_cafes(double precision, double precision, integer, integer);
create function public.nearby_cafes(
  user_lat double precision,
  user_lng double precision,
  radius_m integer default 2000,
  max_results integer default 50
)
returns table (
  id text, name text, category text, brand text, address text,
  lat double precision, lng double precision,
  confidence real, instagram text, verified boolean, source text,
  distance_m double precision
)
language sql stable
set search_path = public, extensions
as $$
  select c.id, c.name, c.category, c.brand, c.address,
         c.lat, c.lng, c.confidence, c.instagram, c.verified, c.source,
         st_distance(c.location, st_makepoint(user_lng, user_lat)::geography) as distance_m
  from cafes c
  where st_dwithin(c.location, st_makepoint(user_lng, user_lat)::geography, radius_m)
  order by distance_m
  limit max_results;
$$;

grant execute on function public.search_areas(text, integer) to anon, authenticated;
grant execute on function public.area_parts(text, text) to anon, authenticated;
grant execute on function public.area_outline(text[]) to anon, authenticated;
grant execute on function public.cafes_in_areas(text[], double precision, double precision, integer) to anon, authenticated;
grant execute on function public.nearby_cafes(double precision, double precision, integer, integer) to anon, authenticated;

-- 4. "Report wrong location" -----------------------------------------------------
-- Visitors can add a report but cannot read, change or delete any.
-- Read them in the Table Editor (the dashboard has full access).
create table if not exists public.cafe_reports (
  id         bigint generated always as identity primary key,
  cafe_id    text not null,
  cafe_name  text not null,
  reason     text not null check (reason in ('wrong_location', 'closed', 'not_a_cafe', 'other')),
  note       text check (note is null or char_length(note) <= 500),
  created_at timestamptz not null default now()
);

alter table public.cafe_reports enable row level security;
drop policy if exists "Anyone can add a report" on public.cafe_reports;
create policy "Anyone can add a report" on public.cafe_reports for insert to anon, authenticated with check (true);
grant insert on public.cafe_reports to anon, authenticated;
