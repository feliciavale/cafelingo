"""
Cafelingo: upload cafes_final.csv and areas.csv to Supabase.

Usage (inside cafelingo/data):
    pip install "psycopg[binary]"
    python load_to_supabase.py

Needs DATABASE_URL in data/.env (this file is ignored by git):
    DATABASE_URL=postgresql://postgres.xxxx:YOUR-PASSWORD@aws-...pooler.supabase.com:5432/postgres
Get it in Supabase: Connect button > "Session pooler" connection string,
then replace [YOUR-PASSWORD] with your database password.

Everything is replaced in one transaction: if anything fails, nothing changes.
Reports in cafe_reports are never touched.
If areas.csv does not exist yet, only the cafes are uploaded and the areas stay as they are.
"""

import os
import sys
from pathlib import Path

try:
    import psycopg
except ImportError:
    sys.exit('Install the database driver first:  pip install "psycopg[binary]"')

CAFES = Path("cafes_final.csv")
AREAS = Path("areas.csv")

CAFE_COLUMNS = [
    "id", "name", "category", "basic_category", "category_path", "confidence", "operating_status",
    "lat", "lng", "address", "locality", "website", "instagram", "social", "phone", "brand",
    "brand_wikidata", "matched_by", "source", "verified", "osm_id", "pin_source",
]


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    env = Path(".env")
    if not url and env.exists():
        for raw in env.read_text(encoding="utf-8").splitlines():
            key, _, value = raw.partition("=")
            if key.strip() == "DATABASE_URL":
                url = value.strip().strip('"').strip("'")
    if not url:
        sys.exit("DATABASE_URL is missing. Put it in data/.env (see the top of this file).")
    if "[YOUR-PASSWORD]" in url:
        sys.exit("Replace [YOUR-PASSWORD] in DATABASE_URL with your database password.")
    return url


def copy_csv(cur, table: str, columns: list[str], path: Path) -> None:
    cols = ", ".join(columns)
    with path.open("rb") as f, cur.copy(
        f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv, HEADER true, NULL '')"
    ) as copy:
        while chunk := f.read(1 << 20):
            copy.write(chunk)


def load_cafes(cur) -> None:
    cur.execute("""
        CREATE TEMP TABLE cafes_in (
          id text, name text, category text, basic_category text, category_path text,
          confidence real, operating_status text, lat double precision, lng double precision,
          address text, locality text, website text, instagram text, social text, phone text,
          brand text, brand_wikidata text, matched_by text, source text, verified boolean,
          osm_id text, pin_source text
        ) ON COMMIT DROP
    """)
    copy_csv(cur, "cafes_in", CAFE_COLUMNS, CAFES)
    cur.execute("SELECT count(*), count(DISTINCT id) FROM cafes_in")
    n, distinct = cur.fetchone()
    if n == 0 or n != distinct:
        raise SystemExit(f"cafes_final.csv looks wrong ({n} rows, {distinct} unique ids). Nothing was changed.")
    cols = ", ".join(CAFE_COLUMNS)
    cur.execute("DELETE FROM cafes")
    cur.execute(f"INSERT INTO cafes ({cols}) SELECT {cols} FROM cafes_in")


def load_areas(cur) -> None:
    cur.execute("""
        CREATE TEMP TABLE areas_in (
          id text, name text, base_name text, kind text, parent text,
          lat double precision, lng double precision, shape_wkt text
        ) ON COMMIT DROP
    """)
    copy_csv(cur, "areas_in", ["id", "name", "base_name", "kind", "parent", "lat", "lng", "shape_wkt"], AREAS)
    cur.execute("SELECT count(*) FROM areas_in")
    if cur.fetchone()[0] == 0:
        raise SystemExit("areas.csv is empty. Nothing was changed.")
    cur.execute("DELETE FROM areas")
    cur.execute("""
        INSERT INTO areas (id, name, base_name, kind, parent, lat, lng, shape)
        SELECT DISTINCT ON (id) id, name, base_name, kind, parent, lat, lng,
               CASE WHEN shape_wkt IS NOT NULL
                    THEN st_multi(st_collectionextract(
                           st_makevalid(st_setsrid(st_geomfromtext(shape_wkt), 4326)), 3))
               END
        FROM areas_in
        ORDER BY id
    """)


def main() -> None:
    if not CAFES.exists():
        sys.exit(f"Can't find {CAFES}. Run crosscheck_osm.py first.")
    with_areas = AREAS.exists()
    if not with_areas:
        print("areas.csv not found: uploading cafes only (the areas in the database stay as they are).")

    with psycopg.connect(database_url()) as conn, conn.cursor() as cur:
        cur.execute("SET search_path = public, extensions")
        load_cafes(cur)
        if with_areas:
            load_areas(cur)
        cur.execute("SELECT count(*), count(*) FILTER (WHERE verified), count(*) FILTER (WHERE source = 'osm') FROM cafes")
        total, verified, osm = cur.fetchone()
        cur.execute("SELECT kind, count(*) FROM areas GROUP BY 1 ORDER BY 1")
        kinds = cur.fetchall()
        conn.commit()

    print(f"\nUploaded {total:,} cafes ({verified:,} verified, {osm:,} added from OpenStreetMap)")
    summary = ", ".join(f"{k} {c:,}" for k, c in kinds) or "none yet"
    print(("Uploaded areas: " if with_areas else "Areas in the database: ") + summary)
    print("Done.")


if __name__ == "__main__":
    main()
