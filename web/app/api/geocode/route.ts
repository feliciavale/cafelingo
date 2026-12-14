import { NextRequest, NextResponse } from "next/server";
import { supabase } from "@/lib/supabase";

// Jabodetabek bounding box: minLng, minLat, maxLng, maxLat
const BBOX = "106.4,-6.8,107.3,-5.9";

// Compass words that split one area into official parts,
// e.g. Tanjung Duren Utara + Tanjung Duren Selatan = Tanjung Duren
const PART_SUFFIX = /\s+(Utara|Selatan|Barat|Timur|Tengah)$/i;

// Photon is only a fallback for streets and buildings, so never wait long for it
const PHOTON_TIMEOUT_MS = 3500;

// Area kinds whose outline is used to show "every cafe inside"
const WHOLE_AREA_KINDS = new Set(["city", "district", "village"]);

// Only kelurahan and kecamatan are combined from parts. Cities are not, because
// "Jakarta Barat/Selatan/Timur/Utara" would leave out Jakarta Pusat.
const PART_KINDS = new Set(["district", "village"]);

export type Place = {
  id: string;
  name: string;
  label: string;
  lat: number;
  lng: number;
  /** Area ids from our areas table. Set when the place is an official area with an outline. */
  areaIds?: string[];
};

type AreaRow = {
  score: number;
  id: string;
  name: string;
  base_name: string;
  kind: string;
  parent: string | null;
  lat: number;
  lng: number;
  has_shape: boolean;
};

type PhotonFeature = {
  geometry: { coordinates: [number, number] };
  properties: {
    osm_id?: number;
    osm_type?: string;
    osm_key?: string;
    name?: string;
    street?: string;
    district?: string;
    locality?: string;
    city?: string;
    county?: string;
  };
};

const normalize = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();

async function searchPhoton(q: string): Promise<PhotonFeature[]> {
  const url = new URL("https://photon.komoot.io/api/");
  url.searchParams.set("q", q);
  url.searchParams.set("limit", "6");
  url.searchParams.set("bbox", BBOX);
  url.searchParams.set("lat", "-6.2");
  url.searchParams.set("lon", "106.8");
  try {
    const res = await fetch(url, {
      headers: { "User-Agent": "Cafelingo (student project)" },
      signal: AbortSignal.timeout(PHOTON_TIMEOUT_MS),
    });
    if (!res.ok) return [];
    const json = (await res.json()) as { features?: PhotonFeature[] };
    return json.features ?? [];
  } catch {
    return []; // slow or down: our own area search still answers
  }
}

function photonPlace(f: PhotonFeature, index: number): Place | null {
  const p = f.properties;
  const name = p.name ?? p.street;
  if (!name) return null;
  const area = [p.district, p.locality, p.city ?? p.county]
    .filter((x): x is string => !!x && x !== name)
    .filter((x, i, arr) => arr.indexOf(x) === i)
    .slice(0, 2);
  const [lng, lat] = f.geometry.coordinates;
  return { id: `photon:${p.osm_type ?? "x"}${p.osm_id ?? index}`, name, label: [name, ...area].join(", "), lat, lng };
}

// GET /api/geocode?q=tanjung duren
export async function GET(req: NextRequest) {
  const q = req.nextUrl.searchParams.get("q")?.trim() ?? "";
  if (q.length < 2) return NextResponse.json({ places: [] });
  if (q.length > 80) return NextResponse.json({ error: "Search is too long" }, { status: 400 });

  const [db, photon] = await Promise.all([
    supabase.rpc("search_areas", { q, max_results: 12 }),
    searchPhoton(q),
  ]);
  if (db.error) console.error("search_areas failed:", db.error);
  const areas = (db.data ?? []) as AreaRow[];

  if (db.error && photon.length === 0) {
    return NextResponse.json({ error: "Location search is unavailable right now" }, { status: 502 });
  }

  // Each place carries a score: our own areas use the database score (text match plus
  // nearby cafes), Photon results come after them.
  const scored: { place: Place; score: number }[] = [];
  const seenIds = new Set<string>();
  const add = (p: Place, score: number) => {
    if (seenIds.has(p.id)) return;
    seenIds.add(p.id);
    scored.push({ place: p, score });
  };

  // 1) A whole area made of parts, e.g. "Tanjung Duren" = Utara + Selatan.
  //    Skipped when the search already names one part ("Tanjung Duren Utara").
  const nq = normalize(q);
  if (!PART_SUFFIX.test(q)) {
    const groups = new Map<string, AreaRow>();
    for (const a of areas) {
      if (!a.has_shape || !PART_KINDS.has(a.kind) || a.base_name === a.name) continue;
      const nb = normalize(a.base_name);
      if (!nb.includes(nq) && !nq.includes(nb)) continue;
      // The parts already sit inside an area with that name (Kelapa Gading Barat/Timur are in
      // the kecamatan Kelapa Gading): that kecamatan is the real whole area, so no combining.
      if ((a.parent ?? "").split(",")[0].trim().toLowerCase() === a.base_name.toLowerCase()) continue;
      const key = `${a.kind}|${a.base_name}|${a.parent ?? ""}`;
      if (!groups.has(key)) groups.set(key, a);
    }
    for (const a of groups.values()) {
      const { data, error } = await supabase.rpc("area_parts", { base: a.base_name, part_kind: a.kind });
      if (error) {
        console.error("area_parts failed:", error);
        continue;
      }
      // Real parts only: same base name, same kecamatan/city, and a compass word on the end.
      // (So "Grogol Utara" + "Grogol Selatan" never pull in the separate kelurahan "Grogol".)
      const parts = ((data ?? []) as { id: string; name: string; parent: string | null; lat: number; lng: number }[])
        .filter((p) => p.name !== a.base_name && (p.parent ?? "") === (a.parent ?? ""));
      if (parts.length < 2) continue;
      const bestPart = Math.max(...areas.filter((x) => parts.some((p) => p.id === x.id)).map((x) => x.score), a.score);
      add({
        id: `area:${parts.map((p) => p.id).join(",")}`,
        name: a.base_name,
        label: [`Whole area: ${parts.map((p) => p.name).join(", ")}`, a.parent].filter(Boolean).join(", "),
        lat: parts.reduce((s, p) => s + p.lat, 0) / parts.length,
        lng: parts.reduce((s, p) => s + p.lng, 0) / parts.length,
        areaIds: parts.map((p) => p.id),
      }, bestPart + 0.01); // just above its own parts
    }
  }

  // 2) Areas from our own database (fast, and handles typos)
  for (const a of areas) {
    add({
      id: a.id,
      name: a.name,
      label: [a.name, a.parent].filter(Boolean).join(", "),
      lat: a.lat,
      lng: a.lng,
      areaIds: a.has_shape && WHOLE_AREA_KINDS.has(a.kind) ? [a.id] : undefined,
    }, a.score);
  }

  // 3) Streets and buildings from Photon, if it answered in time
  const areaNames = new Set(areas.map((a) => normalize(a.name)));
  photon.forEach((f, i) => {
    // Areas normally come from our own table; Photon's areas are only used if the table had none
    const isArea = f.properties.osm_key === "boundary" || f.properties.osm_key === "place";
    if (isArea && areas.length > 0) return;
    const p = photonPlace(f, i);
    if (p && !areaNames.has(normalize(p.name))) add(p, -i); // after our own areas, in Photon's order
  });

  scored.sort((a, b) => b.score - a.score);
  return NextResponse.json({ places: scored.slice(0, 7).map((s) => s.place) });
}
