import { NextRequest, NextResponse } from "next/server";
import { supabase, type Cafe } from "@/lib/supabase";

// GET /api/cafes/nearby?lat=-6.195&lng=106.823&radius=2000&limit=100
export async function GET(req: NextRequest) {
  const p = req.nextUrl.searchParams;
  const lat = Number(p.get("lat"));
  const lng = Number(p.get("lng"));
  const radius = Math.min(Math.max(Number(p.get("radius") ?? 2000), 100), 10000);
  const limit = Math.min(Math.max(Number(p.get("limit") ?? 100), 1), 300);

  if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) {
    return NextResponse.json({ error: "lat and lng are required numbers" }, { status: 400 });
  }

  const { data, error } = await supabase.rpc("nearby_cafes", {
    user_lat: lat,
    user_lng: lng,
    radius_m: Math.round(radius),
    max_results: Math.round(limit),
  });

  if (error) {
    console.error("nearby_cafes failed:", error);
    return NextResponse.json({ error: "Could not load cafes" }, { status: 500 });
  }

  return NextResponse.json({ cafes: (data ?? []) as Cafe[] });
}
