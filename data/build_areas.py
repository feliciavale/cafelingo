"""
Cafelingo: turn the OpenStreetMap areas download into an area list for search.

Usage (inside cafelingo/data, after fetch_osm.py):
    python build_areas.py

Input : osm_areas.json  (from fetch_osm.py)
Output: areas.csv       (what load_to_supabase.py uploads)

Kinds:
  city          kota / kabupaten (admin_level 5)        has an outline
  district      kecamatan (admin_level 6)               has an outline
  village       kelurahan / desa (admin_level 7)        has an outline
  housing       named housing estate, e.g. Greenville   has an outline
  neighbourhood named place point, e.g. Alam Sutera     point only
"""

import csv
import json
import re
import sys
from pathlib import Path

from shapely import make_valid
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

IN = Path("osm_areas.json")
OUT = Path("areas.csv")

ADMIN_KIND = {"5": "city", "6": "district", "7": "village"}
PART_SUFFIX = re.compile(r"\s+(Utara|Selatan|Barat|Timur|Tengah)$", re.IGNORECASE)
SIMPLIFY = 0.00003  # degrees, about 3 m

csv.field_size_limit(2**31 - 1)


def to_multipolygon(geom) -> MultiPolygon | None:
    if geom is None or geom.is_empty:
        return None
    geom = make_valid(geom)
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


def line(points: list[dict]) -> LineString | None:
    coords = [(p["lon"], p["lat"]) for p in points if p]
    return LineString(coords) if len(coords) >= 2 else None


def relation_shape(el: dict) -> MultiPolygon | None:
    outer, inner = [], []
    for m in el.get("members", []):
        if m.get("type") != "way" or not m.get("geometry"):
            continue
        ln = line(m["geometry"])
        if ln is None:
            continue
        (inner if m.get("role") == "inner" else outer).append(ln)
    outer_polys = list(polygonize(outer))
    if not outer_polys:
        return None
    shape = unary_union(outer_polys)
    inner_polys = list(polygonize(inner))
    if inner_polys:
        shape = shape.difference(unary_union(inner_polys))
    return to_multipolygon(shape)


def way_shape(el: dict) -> MultiPolygon | None:
    coords = [(p["lon"], p["lat"]) for p in el.get("geometry", []) if p]
    if len(coords) < 4 or coords[0] != coords[-1]:
        return None
    return to_multipolygon(Polygon(coords))


def main() -> None:
    if not IN.exists():
        sys.exit(f"Can't find {IN}. Run fetch_osm.py first, from the data folder.")
    elements = json.loads(IN.read_text(encoding="utf-8")).get("elements", [])

    areas = []
    skipped = 0
    for el in elements:
        tags = el.get("tags", {})
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        t = el["type"]
        if t == "relation" and tags.get("boundary") == "administrative":
            kind = ADMIN_KIND.get(tags.get("admin_level", ""))
            shape = relation_shape(el) if kind else None
        elif t in ("way", "relation") and tags.get("landuse") == "residential":
            kind = "housing"
            shape = way_shape(el) if t == "way" else relation_shape(el)
        elif t == "node" and tags.get("place"):
            kind, shape = "neighbourhood", None
        else:
            continue
        if kind is None or (kind != "neighbourhood" and shape is None):
            skipped += 1
            continue
        if shape is not None:
            pt = shape.representative_point()
        else:
            pt = Point(el["lon"], el["lat"])
        areas.append({
            "id": f"{t[0].upper()}{el['id']}", "name": name,
            "base_name": PART_SUFFIX.sub("", name), "kind": kind,
            "lat": round(pt.y, 7), "lng": round(pt.x, 7), "shape": shape,
        })

    # Parent names for labels, e.g. "Grogol Petamburan, Jakarta Barat"
    trees = {}
    for k in ("village", "district", "city"):
        items = [a for a in areas if a["kind"] == k]
        trees[k] = (items, STRtree([a["shape"] for a in items]) if items else None)

    def container(pt: Point, kind: str, not_id: str) -> str | None:
        items, tree = trees[kind]
        if tree is None:
            return None
        hits = [items[i] for i in tree.query(pt, predicate="within")]
        hits = [h for h in hits if h["id"] != not_id]
        return min(hits, key=lambda h: h["shape"].area)["name"] if hits else None

    levels = {
        "city": [],
        "district": ["city"],
        "village": ["district", "city"],
        "housing": ["village", "district"],
        "neighbourhood": ["village", "district"],
    }
    for a in areas:
        pt = Point(a["lng"], a["lat"])
        names = [container(pt, k, a["id"]) for k in levels[a["kind"]]]
        a["parent"] = ", ".join(n for n in names if n and n != a["name"])

    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "name", "base_name", "kind", "parent", "lat", "lng", "shape_wkt"])
        for a in areas:
            w.writerow([a["id"], a["name"], a["base_name"], a["kind"], a["parent"],
                        a["lat"], a["lng"], a["shape"].wkt if a["shape"] is not None else ""])

    counts = {}
    for a in areas:
        counts[a["kind"]] = counts.get(a["kind"], 0) + 1
    print("\nAreas built:")
    for k in ("city", "district", "village", "housing", "neighbourhood"):
        print(f"  {k:<14} {counts.get(k, 0):,}")
    print(f"  skipped (no usable outline): {skipped:,}")
    print(f"\nSaved {OUT}")


if __name__ == "__main__":
    main()
