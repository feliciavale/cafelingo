import { NextRequest, NextResponse } from "next/server";
import { supabase, type Cafe } from "@/lib/supabase";

const MAX_RESULTS = 300;
// Area ids: Overture ids (e.g. "fb538875-c9b9-...") or OpenStreetMap ids (e.g. "R5802231")
const ID_PATTERN = /^[A-Za-z0-9-]{1,64}$/;

// GET /api/cafes/in-area?ids=R5802231,R5802232&lat=-6.17&lng=106.78
// Every cafe inside the areas (nearest to lat/lng first), the total count, and the merged outline.
// Outlines come from our own areas table (OpenStreetMap boundaries loaded by data/load_to_supabase.py).
export async function GET(req: NextRequest) {
  const p = req.nextUrl.searchParams;
  const ids = (p.get("ids") ?? "").split(",").filter(Boolean);
  const lat = Number(p.get("lat"));
  const lng = Number(p.get("lng"));

  if (ids.length === 0 || ids.length > 10 || !ids.every((id) => ID_PATTERN.test(id))) {
    return NextResponse.json({ error: "ids must be 1 to 10 area ids" }, { status: 400 });
  }
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) {
    return NextResponse.json({ error: "lat and lng are required numbers" }, { status: 400 });
  }

  const [outline, cafesRes] = await Promise.all([
    supabase.rpc("area_outline", { area_ids: ids }),
    supabase.rpc("cafes_in_areas", {
      area_ids: ids,
      center_lat: lat,
      center_lng: lng,
      max_results: MAX_RESULTS,
    }),
  ]);

  if (outline.error || cafesRes.error) {
    console.error("in-area failed:", outline.error ?? cafesRes.error);
    return NextResponse.json({ error: "Could not load this area" }, { status: 500 });
  }
  if (!outline.data) {
    return NextResponse.json({ error: "No outline found for this area" }, { status: 404 });
  }

  const rows = (cafesRes.data ?? []) as (Cafe & { total_count: number })[];
  const total = rows.length ? Number(rows[0].total_count) : 0;
  const cafes: Cafe[] = rows.map((r) => {
    const { total_count, ...cafe } = r;
    void total_count;
    return cafe;
  });

  return NextResponse.json({ cafes, total, area: JSON.parse(outline.data as string) });
}
