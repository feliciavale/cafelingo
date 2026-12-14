"""
Cafelingo: cross-check Overture cafes with OpenStreetMap.

Usage (inside cafelingo/data, after filter_cafes.py and fetch_osm.py):
    python crosscheck_osm.py

Input : cafes.csv       (Overture cafes from filter_cafes.py)
        osm_cafes.json  (from fetch_osm.py)
Output: cafes_final.csv (what load_to_supabase.py uploads)

Rules, kept strict on purpose so the script never invents a mistake:
1. Verified: an OpenStreetMap cafe with a matching name within 150 m.
   The Overture pin is kept; a missing address or Instagram is filled in from OpenStreetMap.
2. Pin moved: an Overture cafe with no match nearby, whose exact name appears only
   once in Overture and only once in OpenStreetMap, is not a chain, and is distinctive
   (not just "Warkop Ali" or "Roti Bakar 88"), with the OpenStreetMap pin 150 m to 3 km
   away. Further than that, two shops with the same name are more likely than one wrong
   pin, so nothing is moved. OpenStreetMap is mapped by people on the ground.
   Chains (a name that starts several cafe names, like "Foresthree ...") are never
   moved, because a same-named pin further away is usually another branch.
   Every move is listed in moved_pins.csv with map links, so you can spot-check them.
3. Added: OpenStreetMap cafes with a name that match nothing in Overture.
4. Same cafe twice: a similar name AND the same street and house number, pins up to
   1.5 km apart (e.g. two "Siddhi Cafe" at "Jalan Dr Muwardi I 1", 497 m apart). One is kept:
   the verified one, otherwise the one with the higher confidence.
5. Pins to check by hand, when BOTH are true (either one alone flags too many correct cafes):
   - the address names an area (kelurahan, kecamatan, city or a known spot) and every
     area with that name is more than 3 km from the pin, and
   - the address names a street whose other cafes are all more than 3 km away.
   Example: "Starbucks tomang, Jl. Tomang Raya" with the pin 35 km from Tomang.
   Needs areas.csv, so run build_areas_overture.py first. These are NOT removed automatically, because a street
   can be named after a far-away area (Jl. Kelapa Gading in Gading Serpong). They are
   listed in check_these_pins.csv with map links. Add the wrong ones to manual_removals.csv.
Everything else is left as it is.
"""

import csv
import json
import math
import re
import sys
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

IN_CAFES = Path("cafes.csv")
IN_OSM = Path("osm_cafes.json")
OUT = Path("cafes_final.csv")
MOVED_LOG = Path("moved_pins.csv")
CHECK_LOG = Path("check_these_pins.csv")
AREAS_CSV = Path("areas.csv")
SAME_ADDRESS_METERS = 1500
FAR_FROM_AREA_METERS = 3000
MANUAL_REMOVALS = Path("manual_removals.csv")

VERIFY_METERS = 150
CLOSE_METERS = 40  # within this, a looser name match also counts
MOVE_MIN_METERS = 150
MOVE_MAX_METERS = 3_000
MIN_DISTINCTIVE_LETTERS = 5  # letters left after removing generic words
NAME_MATCH = 0.8
CLOSE_NAME_MATCH = 0.6

GENERIC = {
    "kopi", "coffee", "cafe", "kafe", "caffe", "the", "and", "dan", "co", "shop", "kedai",
    "warung", "warkop", "roastery", "roasters", "tea", "house", "kitchen", "bar", "resto",
    "restaurant", "and", "n", "x", "by", "space", "corner", "point", "spot",
    "roti", "bakar", "bakery", "angkringan", "depot", "toko", "rumah", "bakso", "mie",
    "es", "teh", "susu", "jus", "juice", "boba", "dessert", "snack", "makan",
}


def distinctive_letters(name: str) -> int:
    """Letters in the name that are not generic words or numbers, e.g. 'Warkop Ali' -> 3."""
    words = [w for w in normalize(name).split() if w not in GENERIC and not w.isdigit()]
    return sum(len(w) for w in words)

COLUMNS = [
    "id", "name", "category", "basic_category", "category_path", "confidence", "operating_status",
    "lat", "lng", "address", "locality", "website", "instagram", "social", "phone", "brand",
    "brand_wikidata", "matched_by", "source", "verified", "osm_id", "pin_source",
]


def meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371000 * 2 * math.asin(math.sqrt(a))


def normalize(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def compact(name: str) -> str:
    return normalize(name).replace(" ", "")


def similarity(a: str, b: str) -> float:
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    score = SequenceMatcher(None, na.replace(" ", ""), nb.replace(" ", "")).ratio()
    ta, tb = set(na.split()), set(nb.split())
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    # "Kopi Kenangan" inside "Kopi Kenangan Sudirman" counts, plain "Kopi" does not
    if short <= long_ and short - GENERIC:
        score = max(score, 0.9)
    # Same distinctive part, different generic words: "Kedai Kopi Hopeng" = "Warung Hopeng"
    ca, cb = ta - GENERIC, tb - GENERIC
    if ca and cb:
        small, big = (ca, cb) if len(ca) <= len(cb) else (cb, ca)
        if small <= big and sum(len(w) for w in small if not w.isdigit()) >= 4:
            score = max(score, 0.85)
    return score


ADDRESS_NOISE = {"jl", "jln", "jalan", "no", "nomor", "dr", "raya", "kav", "blok", "lt", "lantai"}


def address_parts(address: str | None) -> tuple[str, str]:
    """('muwardi i', 'muwardi i 30') from 'Jl. Dr. Muwardi I No.30 16, RT.5/RW.4'.
    The street words before the first number, and the street plus that number."""
    if not address:
        return "", ""
    text = normalize(address.split(",")[0])
    text = re.sub(r"\b(rt|rw)\s*\d+", " ", text)
    street, number = [], ""
    for w in text.split():
        if w in ADDRESS_NOISE:
            continue
        if any(ch.isdigit() for ch in w):
            number = w
            break
        street.append(w)
    street_key = " ".join(street)
    return street_key, (f"{street_key} {number}" if street_key and number else "")


def instagram_url(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip()
    if v.startswith("http"):
        return v
    handle = v.lstrip("@").strip("/")
    return f"https://www.instagram.com/{handle}" if handle else None


def osm_address(tags: dict) -> str | None:
    if tags.get("addr:full"):
        return tags["addr:full"]
    street = tags.get("addr:street")
    if not street:
        return None
    number = tags.get("addr:housenumber")
    return f"{street} {number}" if number else street


def grid_key(lat: float, lng: float) -> tuple[int, int]:
    return (int(math.floor(lat / 0.005)), int(math.floor(lng / 0.005)))  # about 550 m cells


def main() -> None:
    for p in (IN_CAFES, IN_OSM):
        if not p.exists():
            sys.exit(f"Can't find {p}. Run filter_cafes.py and fetch_osm.py first, from the data folder.")

    with IN_CAFES.open(newline="", encoding="utf-8") as f:
        cafes = list(csv.DictReader(f))
    for c in cafes:
        c["lat"], c["lng"] = float(c["lat"]), float(c["lng"])
        c.update(source="overture", verified="false", osm_id="", pin_source="overture")

    osm = []
    for el in json.loads(IN_OSM.read_text(encoding="utf-8")).get("elements", []):
        tags = el.get("tags", {})
        name = tags.get("name")
        lat = el.get("lat", el.get("center", {}).get("lat"))
        lng = el.get("lon", el.get("center", {}).get("lon"))
        if not name or lat is None or lng is None:
            continue
        osm.append({"osm_id": f"{el['type'][0].upper()}{el['id']}", "name": name,
                    "lat": float(lat), "lng": float(lng), "tags": tags})

    grid = defaultdict(list)
    for i, c in enumerate(cafes):
        grid[grid_key(c["lat"], c["lng"])].append(i)

    def nearby(lat: float, lng: float):
        gy, gx = grid_key(lat, lng)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                yield from grid.get((gy + dy, gx + dx), [])

    # Rule 1: verified matches, best pairs first, each cafe used once
    candidates = []
    for j, o in enumerate(osm):
        for i in nearby(o["lat"], o["lng"]):
            c = cafes[i]
            d = meters(o["lat"], o["lng"], c["lat"], c["lng"])
            if d > VERIFY_METERS:
                continue
            s = similarity(o["name"], c["name"])
            if s >= NAME_MATCH or (d <= CLOSE_METERS and s >= CLOSE_NAME_MATCH):
                candidates.append((s, -d, i, j))
    candidates.sort(reverse=True)
    used_cafe, used_osm = set(), set()
    verified = 0
    for s, _, i, j in candidates:
        if i in used_cafe or j in used_osm:
            continue
        used_cafe.add(i)
        used_osm.add(j)
        c, o = cafes[i], osm[j]
        c["verified"], c["osm_id"] = "true", o["osm_id"]
        c["address"] = c["address"] or osm_address(o["tags"]) or ""
        ig = instagram_url(o["tags"].get("contact:instagram") or o["tags"].get("instagram"))
        c["instagram"] = c["instagram"] or ig or ""
        c["website"] = c["website"] or o["tags"].get("website") or o["tags"].get("contact:website") or ""
        verified += 1

    # Rule 2: move pins, only for names that are unique on both sides and not chains
    overture_names = defaultdict(list)
    for i, c in enumerate(cafes):
        overture_names[compact(c["name"])].append(i)
    osm_names = defaultdict(list)
    for j, o in enumerate(osm):
        osm_names[compact(o["name"])].append(j)
    # Chain detection: the first two words (or the only word) of a name, counted
    # across both datasets. "Foresthree Kemang", "Foresthree Senopati"... -> chain.
    def stem(name: str) -> str:
        return " ".join(normalize(name).split()[:2])

    def first_word(name: str) -> str:
        words = normalize(name).split()
        return words[0] if words else ""

    stem_counts: dict[str, int] = defaultdict(int)
    first_counts: dict[str, int] = defaultdict(int)
    for n in [c["name"] for c in cafes] + [o["name"] for o in osm]:
        stem_counts[stem(n)] += 1
        first_counts[first_word(n)] += 1

    def looks_like_chain(name: str) -> bool:
        fw = first_word(name)
        # a distinctive first word used by several cafes, e.g. "foresthree", "janji", "tomoro"
        if fw and fw not in GENERIC and len(fw) >= 4 and first_counts[fw] >= 3:
            return True
        return stem_counts[stem(name)] >= 3

    moved = []
    moved_rows = []
    for key, idxs in overture_names.items():
        if distinctive_letters(cafes[idxs[0]]["name"]) < MIN_DISTINCTIVE_LETTERS:
            continue
        if len(idxs) != 1 or len(osm_names.get(key, [])) != 1:
            continue
        i, j = idxs[0], osm_names[key][0]
        c, o = cafes[i], osm[j]
        if i in used_cafe or j in used_osm or c.get("brand") or looks_like_chain(c["name"]):
            continue
        d = meters(o["lat"], o["lng"], c["lat"], c["lng"])
        if MOVE_MIN_METERS <= d <= MOVE_MAX_METERS:
            moved.append((c["name"], round(d)))
            moved_rows.append({
                "id": c["id"], "name": c["name"], "meters_moved": round(d),
                "old_pin": f"https://www.google.com/maps?q={c['lat']},{c['lng']}",
                "new_pin": f"https://www.google.com/maps?q={o['lat']},{o['lng']}",
            })
            c["lat"], c["lng"] = o["lat"], o["lng"]
            c.update(verified="true", osm_id=o["osm_id"], pin_source="osm")
            c["address"] = c["address"] or osm_address(o["tags"]) or ""
            used_cafe.add(i)
            used_osm.add(j)

    # Rule 3: add OpenStreetMap cafes that Overture is missing
    added = 0
    for j, o in enumerate(osm):
        if j in used_osm:
            continue
        t = o["tags"]
        cafes.append({
            "id": f"osm-{o['osm_id']}", "name": o["name"], "category": "cafe", "basic_category": "cafe",
            "category_path": "", "confidence": "", "operating_status": "",
            "lat": o["lat"], "lng": o["lng"], "address": osm_address(t) or "",
            "locality": t.get("addr:city", ""), "website": t.get("website") or t.get("contact:website") or "",
            "instagram": instagram_url(t.get("contact:instagram") or t.get("instagram")) or "",
            "social": "", "phone": t.get("phone") or t.get("contact:phone") or "", "brand": t.get("brand", ""),
            "brand_wikidata": t.get("brand:wikidata", ""), "matched_by": "osm",
            "source": "osm", "verified": "true", "osm_id": o["osm_id"], "pin_source": "osm",
        })
        added += 1

    # Rule 4: same cafe twice (similar name, same street and number, pins up to 1.5 km apart)
    for c in cafes:
        c["_street"], c["_street_no"] = address_parts(c.get("address"))
    by_address = defaultdict(list)
    for idx, c in enumerate(cafes):
        if c["_street_no"]:
            by_address[c["_street_no"]].append(idx)
    drop = set()
    for idxs in by_address.values():
        if len(idxs) < 2:
            continue
        for a_pos, a in enumerate(idxs):
            for b in idxs[a_pos + 1:]:
                if a in drop or b in drop:
                    continue
                ca, cb = cafes[a], cafes[b]
                if similarity(ca["name"], cb["name"]) < 0.85:
                    continue
                if meters(ca["lat"], ca["lng"], cb["lat"], cb["lng"]) > SAME_ADDRESS_METERS:
                    continue
                def rank(c):
                    return (c["verified"] == "true", float(c["confidence"] or 0))
                drop.add(b if rank(ca) >= rank(cb) else a)
    same_address_removed = len(drop)
    cafes = [c for i, c in enumerate(cafes) if i not in drop]

    # Rule 5: list pins whose address names an area AND a street that are both far from the pin
    far_from_street: set[str] = set()
    by_street = defaultdict(list)
    for c in cafes:
        if len(c["_street"]) >= 6:
            by_street[c["_street"]].append(c)
    for group in by_street.values():
        if len(group) < 5:
            continue
        lats = sorted(c["lat"] for c in group)
        lngs = sorted(c["lng"] for c in group)
        mid_lat, mid_lng = lats[len(lats) // 2], lngs[len(lngs) // 2]
        typical = sorted(meters(c["lat"], c["lng"], mid_lat, mid_lng) for c in group)[len(group) // 2]
        for c in group:
            if meters(c["lat"], c["lng"], mid_lat, mid_lng) > max(FAR_FROM_AREA_METERS, 4 * typical):
                far_from_street.add(c["id"])
    to_check = []
    if AREAS_CSV.exists():
        from shapely import wkt as shapely_wkt
        from shapely.geometry import Point

        csv.field_size_limit(2**31 - 1)
        named: dict[str, list] = defaultdict(list)
        with AREAS_CSV.open(newline="", encoding="utf-8") as f:
            for a in csv.DictReader(f):
                if a["kind"] == "housing":
                    continue  # estate names ("Green Park") are too common to judge by
                geom = shapely_wkt.loads(a["shape_wkt"]) if a["shape_wkt"] else Point(float(a["lng"]), float(a["lat"]))
                for n in {normalize(a["name"]), normalize(a["base_name"])}:
                    if len(n.replace(" ", "")) >= 6:
                        named[n].append(geom)
        for c in cafes:
            if c["verified"] == "true" or not c.get("address"):
                continue
            words = normalize(c["address"]).split()
            found = {" ".join(words[k:k + n]) for n in (4, 3, 2, 1) for k in range(len(words) - n + 1)}
            pin = Point(c["lng"], c["lat"])
            for name in sorted(found & named.keys(), key=len, reverse=True):
                km = min(g.distance(pin) for g in named[name]) * 111.32
                if km * 1000 > FAR_FROM_AREA_METERS and c["id"] in far_from_street:
                    to_check.append({
                        "id": c["id"], "name": c["name"], "address": c["address"],
                        "area_in_address": name, "km_away": round(km, 1),
                        "pin": f"https://www.google.com/maps?q={c['lat']},{c['lng']}",
                    })
                    break
        to_check.sort(key=lambda r: -r["km_away"])
    else:
        print("areas.csv not found: skipping the address check (run build_areas_overture.py first)")

    # Hand-made removals apply to OpenStreetMap additions too
    removed = 0
    if MANUAL_REMOVALS.exists():
        with MANUAL_REMOVALS.open(newline="", encoding="utf-8") as f:
            remove_ids = {r["id"].strip() for r in csv.DictReader(f) if r.get("id", "").strip()}
        before = len(cafes)
        cafes = [c for c in cafes if c["id"] not in remove_ids]
        removed = before - len(cafes)

    # Pins to check, minus anything already removed by hand
    still_here = {c["id"] for c in cafes}
    to_check = [r for r in to_check if r["id"] in still_here]
    with CHECK_LOG.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "name", "address", "area_in_address", "km_away", "pin"])
        w.writeheader()
        w.writerows(to_check)

    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for c in cafes:
            w.writerow({k: c.get(k, "") if c.get(k) is not None else "" for k in COLUMNS})

    with MOVED_LOG.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "name", "meters_moved", "old_pin", "new_pin"])
        w.writeheader()
        w.writerows(moved_rows)

    print(f"\nOverture cafes         : {len(cafes) - added:,}")
    print(f"OpenStreetMap cafes    : {len(osm):,} (with a name)")
    print(f"Verified by both       : {verified:,}")
    print(f"Pins moved to OSM spot : {len(moved):,}")
    for name, d in sorted(moved, key=lambda x: -x[1]):
        print(f"    {name}  ({d:,} m)")
    print(f"Added from OSM only    : {added:,}")
    print(f"Same cafe twice        : {same_address_removed:,} removed (same name and address)")
    print(f"Removed by hand        : {removed:,}")
    print(f"Pins to check by hand  : {len(to_check):,} (see {CHECK_LOG})")
    print(f"Total in cafes_final   : {len(cafes):,}")
    print(f"\nSaved {OUT} and {MOVED_LOG} (open it to spot-check the moved pins)")


if __name__ == "__main__":
    main()
