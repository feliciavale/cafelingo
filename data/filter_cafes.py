"""
Cafelingo - Step 1b: filter Overture places down to cafes.

Usage (inside cafelingo/data):
    python filter_cafes.py

Input : jabodetabek_places.parquet  (from `overturemaps download ...`)
Output: cafes.geojson  -> drag onto https://geojson.io to eyeball it
        cafes.csv      -> easy to open in Excel / import later

Written for the Overture schema that has `basic_category` and
`taxonomy {primary, hierarchy, alternates}`.
"""

import json
import os
import sys
from pathlib import Path

import csv

import duckdb

SRC = Path("jabodetabek_places.parquet")
OUT_GEOJSON = Path("cafes.geojson")
OUT_CSV = Path("cafes.csv")

# basic_category values that count as a cafe
CAFE_BASIC = ["cafe", "coffee_shop"]

# taxonomy.primary values that count as a cafe (even if basic_category differs)
CAFE_TAXONOMY = [
    "cafe",
    "coffee_shop",
    "coffee_roastery",
    "tea_room",
    "bubble_tea",
]

# Backup: only used when a place has NO category at all
NAME_REGEX = r"(?i)(kopi|coffee|caf[eé]|kafe|espresso|roastery)"

MIN_CONFIDENCE = 0.4

# taxonomy values to throw out even if basic_category says cafe
EXCLUDE_TAXONOMY = ["internet_cafe"]

# Overture has some bad brand names, so fix them by hand
BRAND_FIXES = {
    "j.co galeria bali": "J.CO Donuts & Coffee",
    "Excelso Jember": "Excelso",
    "Kopi Yor - Its Your Kopi": "Kopi Yor",
    "Bengawan Solo Coffee Indonesia": "Bengawan Solo Coffee",
}

# Places to remove by hand (wrong pin, closed, not a cafe...).
# One row per place: id,name,reason. Kept separate so fixes survive a data refresh.
MANUAL_REMOVALS = Path("manual_removals.csv")

# Same cafe listed twice: identical name (ignoring spaces and punctuation)
# with pins closer than this. The copy with an address, then the higher
# confidence, is kept.
DUPLICATE_METERS = 60

# For local testing without the spatial extension (leave unset normally)
NO_SPATIAL = os.environ.get("CAFELINGO_NO_SPATIAL") == "1"


def q(con, sql):
    return con.execute(sql).fetchall()


def main() -> None:
    if not SRC.exists():
        sys.exit(f"Can't find {SRC}. Run this from the cafelingo/data folder.")

    con = duckdb.connect()
    if NO_SPATIAL:
        lat, lng = "lat_test", "lng_test"
    else:
        con.execute("INSTALL spatial; LOAD spatial;")
        lat, lng = "ST_Y(geometry)", "ST_X(geometry)"

    con.execute(f"CREATE VIEW places AS SELECT * FROM read_parquet('{SRC.as_posix()}')")

    basic_sql = ", ".join(f"'{c}'" for c in CAFE_BASIC)
    tax_sql = ", ".join(f"'{c}'" for c in CAFE_TAXONOMY)

    # 1) Every place that looks like a cafe, before quality filters
    con.execute(f"""
        CREATE TABLE candidates AS
        SELECT
            id,
            names.primary                                       AS name,
            basic_category,
            taxonomy.primary                                    AS category,
            array_to_string(taxonomy.hierarchy, ' > ')          AS category_path,
            round(confidence, 3)                                AS confidence,
            operating_status,
            {lat}                                               AS lat,
            {lng}                                               AS lng,
            addresses[1].freeform                               AS address,
            addresses[1].locality                               AS locality,
            websites[1]                                         AS website,
            list_filter(socials, lambda s: s ILIKE '%instagram%')[1] AS instagram,
            socials[1]                                          AS social,
            phones[1]                                           AS phone,
            brand.wikidata                                      AS brand_wikidata,
            brand.names.primary                                 AS brand_raw,
            CASE
                WHEN basic_category IN ({basic_sql})  THEN 'basic_category'
                WHEN taxonomy.primary IN ({tax_sql})  THEN 'taxonomy'
                ELSE 'name_only'
            END                                                 AS matched_by
        FROM places
        WHERE names.primary IS NOT NULL
          AND (
                basic_category IN ({basic_sql})
             OR taxonomy.primary IN ({tax_sql})
             OR (basic_category IS NULL AND taxonomy.primary IS NULL
                 AND regexp_matches(names.primary, '{NAME_REGEX}'))
          )
    """)

    # 2) Clean brand names: one name per Wikidata brand ID
    #    (fixes things like "j.co galeria bali" -> most common J.CO spelling)
    con.execute("""
        CREATE TABLE brand_names AS
        SELECT brand_wikidata, mode(brand_raw) AS brand
        FROM candidates
        WHERE brand_wikidata IS NOT NULL AND brand_raw IS NOT NULL
        GROUP BY 1
    """)

    # 3) Quality filters
    exclude_sql = ", ".join(f"'{c}'" for c in EXCLUDE_TAXONOMY)
    con.execute("CREATE TABLE brand_fixes (raw VARCHAR, fixed VARCHAR)")
    con.executemany("INSERT INTO brand_fixes VALUES (?, ?)", list(BRAND_FIXES.items()))

    con.execute(f"""
        CREATE TABLE cafes AS
        SELECT c.* EXCLUDE (brand_raw),
               coalesce(f.fixed, b.brand, c.brand_raw) AS brand
        FROM candidates c
        LEFT JOIN brand_names b USING (brand_wikidata)
        LEFT JOIN brand_fixes f ON f.raw = coalesce(b.brand, c.brand_raw)
        WHERE coalesce(c.operating_status, 'open') <> 'permanently_closed'
          AND c.confidence >= {MIN_CONFIDENCE}
          AND coalesce(c.category, '') NOT IN ({exclude_sql})
        ORDER BY c.name
    """)

    # 4) Remove places listed in manual_removals.csv
    removed_manual = 0
    if MANUAL_REMOVALS.exists():
        with MANUAL_REMOVALS.open(newline="", encoding="utf-8") as f:
            ids = [row["id"].strip() for row in csv.DictReader(f) if row.get("id", "").strip()]
        if ids:
            con.execute("CREATE TABLE manual_ids (id VARCHAR)")
            con.executemany("INSERT INTO manual_ids VALUES (?)", [(i,) for i in ids])
            removed_manual = q(con, "SELECT count(*) FROM cafes WHERE id IN (SELECT id FROM manual_ids)")[0][0]
            con.execute("DELETE FROM cafes WHERE id IN (SELECT id FROM manual_ids)")

    # 5) Remove duplicates (same name, pins within DUPLICATE_METERS)
    con.execute("""
        CREATE MACRO meters(a1, o1, a2, o2) AS
            6371000 * 2 * asin(sqrt(
                power(sin(radians(a2 - a1) / 2), 2)
                + cos(radians(a1)) * cos(radians(a2)) * power(sin(radians(o2 - o1) / 2), 2)))
    """)
    con.execute(r"""
        CREATE TABLE norm AS
        SELECT id, lower(regexp_replace(name, '[^a-zA-Z0-9]', '', 'g')) AS nn,
               lat, lng, confidence, address IS NOT NULL AS has_address
        FROM cafes
    """)
    pairs = q(con, f"""
        SELECT a.id, b.id FROM norm a JOIN norm b
          ON a.nn = b.nn AND a.nn <> '' AND a.id < b.id
         AND abs(a.lat - b.lat) < 0.001 AND abs(a.lng - b.lng) < 0.001
         AND meters(a.lat, a.lng, b.lat, b.lng) < {DUPLICATE_METERS}
    """)
    parent: dict[str, str] = {}

    def root(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        parent[root(a)] = root(b)
    groups: dict[str, list[str]] = {}
    for x in parent:
        groups.setdefault(root(x), []).append(x)
    rank = {r[0]: (r[1], r[2] or 0) for r in q(con, "SELECT id, has_address, confidence FROM norm")}
    duplicate_ids = []
    for members in groups.values():
        members.sort(key=lambda i: (rank[i][0], rank[i][1], i), reverse=True)
        duplicate_ids += members[1:]
    if duplicate_ids:
        con.execute("CREATE TABLE dup_ids (id VARCHAR)")
        con.executemany("INSERT INTO dup_ids VALUES (?)", [(i,) for i in duplicate_ids])
        con.execute("DELETE FROM cafes WHERE id IN (SELECT id FROM dup_ids)")

    # --- Summary ---------------------------------------------------------
    total = q(con, "SELECT count(*) FROM places")[0][0]
    cand = q(con, "SELECT count(*) FROM candidates")[0][0]
    n = q(con, "SELECT count(*) FROM cafes")[0][0]
    print(f"\nAll places          : {total:,}")
    print(f"Cafe candidates     : {cand:,}")
    print(f"Kept after filters  : {n:,}")
    print(f"  removed by hand   : {removed_manual:,} (manual_removals.csv)")
    print(f"  duplicates removed: {len(duplicate_ids):,}")

    print("\nWhy candidates were dropped:")
    for reason, cnt in q(con, f"""
        SELECT CASE
                 WHEN operating_status = 'permanently_closed' THEN 'permanently closed'
                 WHEN confidence < {MIN_CONFIDENCE} THEN 'confidence < {MIN_CONFIDENCE}'
               END AS reason, count(*)
        FROM candidates
        WHERE operating_status = 'permanently_closed' OR confidence < {MIN_CONFIDENCE}
        GROUP BY 1 ORDER BY 2 DESC
    """):
        print(f"  {reason:<28} {cnt:,}")

    print("\nConfidence spread of candidates:")
    for bucket, cnt in q(con, """
        SELECT floor(confidence * 10) / 10 AS b, count(*)
        FROM candidates GROUP BY 1 ORDER BY 1
    """):
        print(f"  {bucket:>4}  {cnt:,}")

    print("\nKept, by how they matched:")
    for m, cnt in q(con, "SELECT matched_by, count(*) FROM cafes GROUP BY 1 ORDER BY 2 DESC"):
        print(f"  {m:<16} {cnt:,}")

    print("\nTop categories (taxonomy.primary):")
    for cat, cnt in q(con, """
        SELECT coalesce(category, '(none)'), count(*) c
        FROM cafes GROUP BY 1 ORDER BY c DESC LIMIT 12
    """):
        print(f"  {cat:<28} {cnt:,}")

    print("\nTop brands (cleaned):")
    for b, cnt in q(con, """
        SELECT brand, count(*) c FROM cafes
        WHERE brand IS NOT NULL GROUP BY 1 ORDER BY c DESC LIMIT 12
    """):
        print(f"  {b:<28} {cnt:,}")

    with_ig = q(con, "SELECT count(*) FROM cafes WHERE instagram IS NOT NULL")[0][0]
    print(f"\nWith an Instagram link: {with_ig:,}")

    # --- Write CSV ---------------------------------------------------------
    con.execute(f"COPY cafes TO '{OUT_CSV.as_posix()}' (HEADER, DELIMITER ',')")

    # --- Write GeoJSON (plain Python, no GDAL needed) ----------------------
    cur = con.execute("SELECT * FROM cafes")
    cols = [d[0] for d in cur.description]
    features = []
    for row in cur.fetchall():
        props = dict(zip(cols, row))
        la, ln = props.pop("lat"), props.pop("lng")
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [ln, la]},
            "properties": props,
        })
    OUT_GEOJSON.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False, default=float),
        encoding="utf-8",
    )

    print(f"\nSaved {OUT_CSV} and {OUT_GEOJSON}")


if __name__ == "__main__":
    main()