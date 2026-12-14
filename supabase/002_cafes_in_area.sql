-- Cafes inside an area outline (GeoJSON Polygon or MultiPolygon).
-- Used for "whole area" searches like Tanjung Duren (Utara + Selatan).
create or replace function public.cafes_in_area(
  area_geojson text,
  center_lat double precision,
  center_lng double precision,
  max_results integer default 300
)
returns table (
  id text, name text, category text, brand text, address text,
  lat double precision, lng double precision,
  confidence real, instagram text, distance_m double precision,
  total_count bigint
)
language sql stable
set search_path = public, extensions
as $$
  with area as (
    -- make_valid fixes outlines where two parts share an edge
    select st_makevalid(st_setsrid(st_geomfromgeojson(area_geojson), 4326)) as g
  )
  select c.id, c.name, c.category, c.brand, c.address,
         c.lat, c.lng, c.confidence, c.instagram,
         st_distance(c.location, st_makepoint(center_lng, center_lat)::geography) as distance_m,
         count(*) over () as total_count
  from cafes c, area
  where st_intersects(area.g, c.location::geometry)
  order by distance_m
  limit max_results;
$$;

grant execute on function public.cafes_in_area(text, double precision, double precision, integer)
  to anon, authenticated;
