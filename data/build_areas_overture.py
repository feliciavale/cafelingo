"""
Cafelingo: build the area list from Overture's boundary data (instead of Overpass).

Usage (inside cafelingo/data):
    overturemaps download --bbox=106.4,-6.8,107.3,-5.9 -f geoparquet --type=division_area -o jabodetabek_division_areas.parquet
    overturemaps download --bbox=106.4,-6.8,107.3,-5.9 -f geoparquet --type=division -o jabodetabek_divisions.parquet
    python build_areas_overture.py

Output: areas.csv (what load_to_supabase.py uploads). Same format as build_areas.py.

Overture names its levels differently; this is how they map:
  county                      -> city      (kota / kabupaten)      outline
  localadmin                  -> district  (kecamatan)             outline
  locality (village/town)     -> village   (kelurahan / desa)      outline
  macrohood                   -> neighbourhood (Alam Sutera, BSD)  outline, searched by radius
  neighborhood / microhood    -> housing (or a point if no outline)
  locality "hamlet"           -> left out (thousands of tiny dusun that crowd the search)
Overture boundaries come from OpenStreetMap: (c) OpenStreetMap contributors, ODbL.
"""

import csv
import re
import sys
from pathlib import Path

import duckdb
from shapely import make_valid, wkt
from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.strtree import STRtree

DIVISIONS = Path("jabodetabek_divisions.parquet")
AREAS = Path("jabodetabek_division_areas.parquet")
OUT = Path("areas.csv")

# Jabodetabek box: only places whose point is inside it
MIN_LNG, MIN_LAT, MAX_LNG, MAX_LAT = 106.4, -6.8, 107.3, -5.9

PART_SUFFIX = re.compile(r"\s+(Utara|Selatan|Barat|Timur|Tengah)$", re.IGNORECASE)
SIMPLIFY = 0.00003  # degrees, about 3 m

# Well-known cafe spots that are streets or estates, not official areas, so Overture
# does not have them (or only has a same-named place elsewhere, like Kemang in Bogor).
# Each point is the middle (median) of the cafes whose address names that street or estate.
CURATED = [
    ("curated-kemang", "Kemang", -6.2598, 106.8153),                     # 73 cafes on Kemang Raya
    ("curated-senopati", "Senopati", -6.2308, 106.8082),                 # 20 cafes on Jl. Senopati
    ("curated-greenville", "Greenville", -6.1710, 106.7761),             # 8 cafes in Green Ville
    ("curated-pik", "Pantai Indah Kapuk (PIK)", -6.1066, 106.7411),      # 36 cafes, Jakarta Utara side
    ("curated-margonda", "Margonda", -6.3729, 106.8324),                 # 77 cafes on Jl. Margonda
    ("curated-gading-serpong", "Gading Serpong", -6.2436, 106.6285),     # 78 cafes in Gading Serpong
]


def to_multipolygon(text: str | None) -> MultiPolygon | None:
    if not text:
        return None
    geom = make_valid(wkt.loads(text))
    parts = []
    for g in getattr(geom, "geoms", [geom]):
        if isinstance(g, Polygon) and not g.is_empty:
            parts.append(g)
        elif isinstance(g, MultiPolygon):
            parts.extend(p for p in g.geoms if not p.is_empty)
    if not parts:
        return None
    mp = MultiPolygon(parts).simplify(SIMPLIFY, preserve_topology=True)
    if isinstance(mp, Polygon):
        mp = MultiPolygon([mp])
    return mp if isinstance(mp, MultiPolygon) and not mp.is_empty else None


def kind_for(subtype: str, local_type: str | None, has_shape: bool) -> str | None:
    if subtype == "county":
        return "city" if has_shape else None
    if subtype == "localadmin":
        return "district" if has_shape else None
    if subtype == "locality":
        if local_type == "hamlet":
            return None
        return "village" if has_shape else "neighbourhood"
    if subtype == "macrohood":
        return "neighbourhood"
    if subtype in ("neighborhood", "microhood"):
        return "housing" if has_shape else "neighbourhood"
    return None


def main() -> None:
    for p in (DIVISIONS, AREAS):
        if not p.exists():
            sys.exit(f"Can't find {p}. Run the two overturemaps downloads first (see the top of this file).")

    con = duckdb.connect()
    # geometry::VARCHAR gives WKT text without needing the spatial extension.
    # The division point is its bbox corner (a point's bbox is the point itself).
    rows = con.execute(f"""
        WITH land AS (
            SELECT division_id, any_value(geometry::VARCHAR) AS shape_wkt
            FROM read_parquet('{AREAS.as_posix()}')
            WHERE class = 'land'
            GROUP BY division_id
        )
        SELECT d.id, d.names.primary AS name, d.subtype, d.local_type['en'] AS local_type,
               d.bbox.ymin AS lat, d.bbox.xmin AS lng, l.shape_wkt,
               list_transform(
                 list_filter(d.hierarchies[1], lambda h: h.subtype IN ('county', 'localadmin', 'locality')
                                                     AND h.division_id <> d.id),
                 lambda h: h.name) AS parents
        FROM read_parquet('{DIVISIONS.as_posix()}') d
        LEFT JOIN land l ON l.division_id = d.id
        WHERE d.names.primary IS NOT NULL
          AND d.subtype IN ('county', 'localadmin', 'locality', 'macrohood', 'neighborhood', 'microhood')
          AND d.bbox.xmin BETWEEN {MIN_LNG} AND {MAX_LNG}
          AND d.bbox.ymin BETWEEN {MIN_LAT} AND {MAX_LAT}
    """).fetchall()

    areas, counts, skipped = [], {}, 0
    for div_id, name, subtype, local_type, lat, lng, shape_wkt, parents in rows:
        shape = to_multipolygon(shape_wkt)
        kind = kind_for(subtype, local_type, shape is not None)
        if kind is None:
            skipped += 1
            continue
        if shape is not None:
            pt = shape.representative_point()
            lat, lng = pt.y, pt.x
        # Most specific first, two levels: "Grogol Petamburan, Jakarta Barat"
        parent_names = [p for p in reversed(parents or []) if p and p != name][:2]
        areas.append([
            div_id, name.strip(), PART_SUFFIX.sub("", name.strip()), kind, ", ".join(parent_names),
            round(lat, 7), round(lng, 7), shape.wkt if shape is not None else "",
        ])
        counts[kind] = counts.get(kind, 0) + 1

    # Curated spots, labelled with the kelurahan and kecamatan they sit in
    shaped = {k: [a for a in areas if a[3] == k and a[7]] for k in ("village", "district")}
    trees = {k: (v, STRtree([wkt.loads(a[7]) for a in v])) for k, v in shaped.items() if v}

    def inside(pt: Point, kind: str) -> str | None:
        if kind not in trees:
            return None
        items, tree = trees[kind]
        hits = tree.query(pt, predicate="within")
        return items[hits[0]][1] if len(hits) else None

    for cid, name, lat, lng in CURATED:
        pt = Point(lng, lat)
        parent = ", ".join(n for n in (inside(pt, "village"), inside(pt, "district")) if n)
        areas.append([cid, name, name, "neighbourhood", parent, lat, lng, ""])
        counts["neighbourhood"] = counts.get("neighbourhood", 0) + 1

    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "name", "base_name", "kind", "parent", "lat", "lng", "shape_wkt"])
        w.writerows(areas)

    print("\nAreas built from Overture:")
    for k in ("city", "district", "village", "housing", "neighbourhood"):
        print(f"  {k:<14} {counts.get(k, 0):,}")
    print(f"  left out (hamlets, no outline): {skipped:,}")
    print(f"\nSaved {OUT}")


if __name__ == "__main__":
    main()
