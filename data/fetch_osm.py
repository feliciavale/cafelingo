"""
Cafelingo: download cafes and areas for Jabodetabek from OpenStreetMap.

Usage (inside cafelingo/data):
    python fetch_osm.py

Output: osm_cafes.json  (amenity=cafe)
        osm_areas.json  (kelurahan, kecamatan, cities, neighbourhoods, housing estates)

Uses the public Overpass API (free, no key). The areas download is large and
can take a few minutes. If a server is busy, the script tries the next one.
OpenStreetMap data is (c) OpenStreetMap contributors, ODbL.
"""

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# south, west, north, east (same Jabodetabek box as the Overture download)
BBOX = "-6.8,106.4,-5.9,107.3"

# Public Overpass servers. If one is blocked or busy, the next one is tried.
SERVERS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

CAFES_QUERY = f"""
[out:json][timeout:300];
(
  node["amenity"="cafe"]({BBOX});
  way["amenity"="cafe"]({BBOX});
);
out center tags;
"""

# The areas are downloaded in smaller pieces, because one big request times out.
# admin_level 5 = kota/kabupaten, 6 = kecamatan, 7 = kelurahan/desa
ADMIN_QUERY = """
[out:json][timeout:900];
relation["boundary"="administrative"]["admin_level"="{level}"]["name"]({bbox});
out geom;
"""

HOUSING_QUERY = """
[out:json][timeout:600];
(
  way["landuse"="residential"]["name"]({bbox});
  relation["landuse"="residential"]["name"]({bbox});
);
out geom;
"""

PLACES_QUERY = f"""
[out:json][timeout:300];
node["place"~"^(suburb|neighbourhood|quarter)$"]["name"]({BBOX});
out;
"""


def tiles(rows: int = 3, cols: int = 3) -> list[str]:
    """Split the Jabodetabek box into smaller boxes (south,west,north,east)."""
    s, w, n, e = (float(x) for x in BBOX.split(","))
    out = []
    for r in range(rows):
        for c in range(cols):
            out.append(",".join(f"{v:.4f}" for v in (
                s + (n - s) * r / rows, w + (e - w) * c / cols,
                s + (n - s) * (r + 1) / rows, w + (e - w) * (c + 1) / cols,
            )))
    return out


def readable(body: bytes) -> str:
    """Turn an Overpass error page into one short line."""
    text = re.sub(r"<[^>]+>", " ", body.decode("utf-8", "replace"))
    text = re.sub(r"\s+", " ", text).strip()
    i = text.lower().find("error")
    return (text[i:] if i >= 0 else text)[:300]


def overpass(query: str, label: str) -> dict:
    data = urllib.parse.urlencode({"data": query}).encode()
    last_error = None
    for server in SERVERS:
        for attempt in (1, 2):
            print(f"Downloading {label} from {server} (try {attempt})...")
            req = urllib.request.Request(
                server,
                data=data,
                headers={
                    "User-Agent": "Cafelingo data script (student project)",
                    "Accept": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=900) as res:
                    body = res.read()
                try:
                    payload = json.loads(body)
                except json.JSONDecodeError:
                    # The server answered with an error page instead of map data
                    raise RuntimeError(f"the server said: {readable(body)}")
                if payload.get("remark") and "error" in payload["remark"].lower():
                    raise RuntimeError(payload["remark"])
                return payload
            except urllib.error.HTTPError as e:
                last_error = f"HTTP {e.code}: {readable(e.read())}"
                print(f"  failed: {last_error}")
            except (urllib.error.URLError, TimeoutError, OSError, RuntimeError) as e:
                last_error = e
                print(f"  failed: {e}")
                if "10060" in str(e) or "timed out" in str(e).lower():
                    break  # this server is unreachable from here, try the next one
            time.sleep(10)
    sys.exit(
        f"Could not download {label}: {last_error}\n"
        "The parts that finished are saved in osm_parts/. Wait 10 to 30 minutes and run "
        "python fetch_osm.py again; it continues where it stopped."
    )


def main() -> None:
    cafes_file = Path("osm_cafes.json")
    if cafes_file.exists() and cafes_file.stat().st_size > 100:
        print("osm_cafes.json already exists, skipping the cafes download (delete it to download again)")
    else:
        cafes = overpass(CAFES_QUERY, "cafes")
        cafes_file.write_text(json.dumps(cafes), encoding="utf-8")
        print(f"Saved osm_cafes.json ({len(cafes.get('elements', [])):,} cafes)")

    # Each part is saved as soon as it arrives, so a retry only downloads what is missing
    parts_dir = Path("osm_parts")
    parts_dir.mkdir(exist_ok=True)
    parts = [(f"admin_{lvl}", name, ADMIN_QUERY.format(level=lvl, bbox=BBOX))
             for lvl, name in (("5", "cities"), ("6", "kecamatan"), ("7", "kelurahan / desa"))]
    parts += [(f"housing_{i}", f"housing estates, part {i} of 9", HOUSING_QUERY.format(bbox=box))
              for i, box in enumerate(tiles(), start=1)]
    parts.append(("places", "neighbourhood names", PLACES_QUERY))

    for key, name, query in parts:
        part_file = parts_dir / f"{key}.json"
        if part_file.exists():
            print(f"{name}: already downloaded")
            continue
        payload = overpass(query, name)
        part_file.write_text(json.dumps(payload), encoding="utf-8")
        print(f"  got {len(payload.get('elements', [])):,} {name}")

    elements: dict[tuple[str, int], dict] = {}
    for key, _, _ in parts:
        for el in json.loads((parts_dir / f"{key}.json").read_text(encoding="utf-8")).get("elements", []):
            elements.setdefault((el["type"], el["id"]), el)

    Path("osm_areas.json").write_text(json.dumps({"elements": list(elements.values())}), encoding="utf-8")
    print(f"Saved osm_areas.json ({len(elements):,} areas)")


if __name__ == "__main__":
    main()
