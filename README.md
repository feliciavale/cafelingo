<p align="center">
  <img src="assets/logo/cafelingo_logo.png" alt="Cafélingo logo: a cat hugging a coffee mug" width="320">
</p>

# Cafélingo
**Live site: [cafelingo.vercel.app](https://cafelingo.vercel.app/)**

**Privacy policy: [cafelingo.vercel.app/privacy](https://cafelingo.vercel.app/privacy)**

A cafe finder for Jabodetabek (Jakarta, Bogor, Depok, Tangerang, Bekasi). Search an area or use your location, and see the cafes on a map with addresses and directions.

![Cafélingo showing every cafe inside Tanjung Duren on the map](docs/screenshot.png)

> Status: live.

## What it does

- **Map and list of cafes near a place.** Search an area, pick a quick spot (Senopati, Kemang, Greenville, Alam Sutera, BSD City, PIK, Kelapa Gading, Margonda), use your location, or move the map and press "Search this area". Radius from 500 m to 5 km.
- **Whole-area search.** Search "Tanjung Duren" and get every cafe inside both Tanjung Duren Utara and Tanjung Duren Selatan, with the official boundary drawn on the map. Works for any kelurahan, kecamatan or city.
- **Typo-tolerant area search.** "alam sutra" finds Alam Sutera. Places with more cafes nearby rank first, so "kemang" finds Kemang in Jakarta Selatan before Kemang in Bogor.
- **Cafe details.** Address, category, Instagram when known, and directions in Google Maps to the cafe's exact pin.
- **Verified locations.** Cafes that also appear in OpenStreetMap are marked "Location confirmed on OpenStreetMap".
- **Report a problem.** Visitors can report a wrong location, a closed cafe, or a place that is not a cafe. Reports go to a table that only the owner can read.
- **Works on phones.** The map sits on top and the list scrolls underneath.

## The data

| | |
|---|---|
| Cafes | 16,565 |
| Confirmed by OpenStreetMap | 1,839 |
| Areas | 13 cities, 143 kecamatan, 970 kelurahan/desa, plus housing estates and named neighbourhoods |

Where it comes from:

1. **Overture Maps places** for Jabodetabek, filtered to cafes and coffee shops (confidence 0.4 and up, permanently closed places removed).
2. **OpenStreetMap cafes**, used to cross-check Overture. Matching names within 150 m are marked verified. A clearly wrong pin is moved to the OpenStreetMap location only when the name is distinctive, unique in both sources, not a chain, and less than 3 km away. Cafes that Overture is missing are added.
3. **Clean-up.** Duplicates (same name and address) are merged, and known wrong pins are removed through `data/manual_removals.csv`.
4. **Areas** come from Overture's boundary data (built from OpenStreetMap), plus a few well-known spots that are streets or estates rather than official areas, such as Kemang and Senopati. Their points are the middle of the cafes on that street.

Most cafe records come from business pages where owners set the pin themselves, so a pin can be on the right street but not on the exact building. Verified cafes are the most reliable.

## Tech stack

- **App:** Next.js 16 (App Router, TypeScript), Tailwind CSS 4
- **Map:** MapLibre GL JS with free OpenFreeMap tiles (no API key)
- **Database:** Supabase (Postgres with PostGIS for distance and boundary queries, pg_trgm for typo-tolerant search)
- **Data pipeline:** Python with DuckDB and Shapely
- **Street and building search:** Photon (OpenStreetMap geocoder), used only as a fallback with a short timeout

## Project structure

```
cafelingo/
├── assets/logo/        logo source
├── data/               Python scripts that build the cafe and area data
├── supabase/           SQL to run in the Supabase SQL Editor, in order
└── web/                the Next.js app
    ├── app/
    │   ├── api/        geocode, cafes/nearby, cafes/in-area, report
    │   └── components/ CafeMap, LocationSearch, ReportProblem
    └── lib/            Supabase client
```

## Running it locally

### 1. Database

Create a Supabase project, then run these files in the SQL Editor, in order:

1. `supabase/001_init.sql`
2. `supabase/002_cafes_in_area.sql`
3. `supabase/004_osm_areas_reports.sql`
4. `supabase/005_search_ranking.sql`

(`003` was a one-time clean-up and is not needed for a new database.)

### 2. Data

Needs Python 3.12 and the `overturemaps` command line tool. From `data/`:

```bash
pip install overturemaps duckdb shapely "psycopg[binary]"

# Overture cafes and areas for the Jabodetabek box
overturemaps download --bbox=106.4,-6.8,107.3,-5.9 -f geoparquet --type=place -o jabodetabek_places.parquet
overturemaps download --bbox=106.4,-6.8,107.3,-5.9 -f geoparquet --type=division_area -o jabodetabek_division_areas.parquet
overturemaps download --bbox=106.4,-6.8,107.3,-5.9 -f geoparquet --type=division -o jabodetabek_divisions.parquet

python filter_cafes.py          # Overture places -> cafes.csv
python fetch_osm.py             # OpenStreetMap cafes (needs a working Overpass server)
python build_areas_overture.py  # areas.csv
python crosscheck_osm.py        # cafes_final.csv, moved_pins.csv, check_these_pins.csv
python load_to_supabase.py      # uploads cafes and areas
```

`load_to_supabase.py` reads `DATABASE_URL` from `data/.env` (Supabase > Connect > Session pooler). That file is ignored by git.

### 3. App

From `web/`, create `.env.local`:

```
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-publishable-key
```

Use the publishable (anon) key only. The database only allows reading cafes and areas and adding reports.

```bash
npm install
npm run dev
```

Open http://localhost:3000.

## Credits and licences

- Cafe data: [Overture Maps Foundation](https://overturemaps.org) (CDLA Permissive 2.0)
- Cafe data, areas and map data: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL)
- Map tiles: [OpenFreeMap](https://openfreemap.org), © OpenMapTiles
- Place search: [Photon](https://photon.komoot.io) by komoot
- Font: Sniglet (SIL Open Font License)
