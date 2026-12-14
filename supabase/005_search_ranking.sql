-- Cafelingo 005: rank area search by how many cafes are nearby.
-- So "kemang" finds Kemang in Jakarta Selatan before Kemang in Bogor,
-- and "grogol" finds Grogol in Jakarta Barat before Grogol in Depok.
-- Run once in the Supabase SQL Editor (after 004). Safe to run again.

create or replace function public.search_areas(q text, max_results integer default 12)
returns table (
  id text, name text, base_name text, kind text, parent text,
  lat double precision, lng double precision, has_shape boolean, score real
)
language sql stable
set search_path = public, extensions
as $$
  with matches as (
    select a.*,
           greatest(
             similarity(lower(a.name), lower(trim(q))),
             word_similarity(lower(trim(q)), lower(a.name)),
             similarity(lower(a.base_name), lower(trim(q)))
           )
           + case when lower(a.name) = lower(trim(q)) or lower(a.base_name) = lower(trim(q)) then 1
                  when lower(a.name) like lower(trim(q)) || '%' then 0.5
                  else 0 end
           + case a.kind when 'district' then 0.15 when 'village' then 0.12 when 'city' then 0.1
                         when 'neighbourhood' then 0.08 else 0 end
           as text_score
    from areas a
    where length(trim(q)) >= 2
      and (lower(a.name) like '%' || lower(trim(q)) || '%'
           or lower(trim(q)) <% lower(a.name)
           or lower(a.base_name) % lower(trim(q)))
  ),
  -- Only the best text matches get the (slightly slower) cafe count
  top as (
    select * from matches order by text_score desc, name limit 40
  ),
  ranked as (
    select t.*,
           t.text_score
           -- up to +0.6 for places with many cafes within 1.5 km
           + least(ln(1 + (
               select count(*) from cafes c
               where st_dwithin(c.location, st_makepoint(t.lng, t.lat)::geography, 1500)
             )) / 8.0, 0.6) as score
    from top t
  )
  select r.id, r.name, r.base_name, r.kind, r.parent, r.lat, r.lng,
         r.shape is not null, r.score::real
  from ranked r
  order by r.score desc, r.name
  limit max_results;
$$;

grant execute on function public.search_areas(text, integer) to anon, authenticated;

-- Merged outline without the thin seam where two kelurahan borders don't quite meet
-- (closes gaps up to about 2 m; only the drawn outline, not which cafes are inside)
create or replace function public.area_outline(area_ids text[])
returns text
language sql stable
set search_path = public, extensions
as $$
  select st_asgeojson(
           st_multi(st_collectionextract(st_makevalid(
             st_buffer(st_buffer(st_union(a.shape), 0.00002, 'join=mitre'), -0.00002, 'join=mitre')
           ), 3)), 6)
  from areas a
  where a.id = any(area_ids) and a.shape is not null;
$$;

grant execute on function public.area_outline(text[]) to anon, authenticated;
