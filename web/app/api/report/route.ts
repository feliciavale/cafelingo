import { NextRequest, NextResponse } from "next/server";
import { supabase } from "@/lib/supabase";

const REASONS = new Set(["wrong_location", "closed", "not_a_cafe", "other"]);
const MAX_NOTE = 500;

// Light protection against someone sending hundreds of reports.
// (Kept in memory, so it resets when the server restarts. Fine for this size of site.)
const WINDOW_MS = 10 * 60 * 1000;
const MAX_PER_WINDOW = 10;
const recent = new Map<string, number[]>();

function tooMany(ip: string) {
  const now = Date.now();
  // Forget addresses that have not sent a report in the last 10 minutes
  for (const [key, list] of recent) {
    if (list.every((t) => now - t >= WINDOW_MS)) recent.delete(key);
  }
  const times = (recent.get(ip) ?? []).filter((t) => now - t < WINDOW_MS);
  times.push(now);
  recent.set(ip, times);
  return times.length > MAX_PER_WINDOW;
}

// POST /api/report  { cafeId, cafeName, reason, note? }
export async function POST(req: NextRequest) {
  const ip = req.headers.get("x-forwarded-for")?.split(",")[0].trim() || "unknown";
  if (tooMany(ip)) {
    return NextResponse.json({ error: "Too many reports. Please try again later." }, { status: 429 });
  }

  let body: Record<string, unknown>;
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "Invalid request" }, { status: 400 });
  }

  const cafeId = typeof body.cafeId === "string" ? body.cafeId.trim() : "";
  const cafeName = typeof body.cafeName === "string" ? body.cafeName.trim() : "";
  const reason = typeof body.reason === "string" ? body.reason : "";
  const note = typeof body.note === "string" ? body.note.trim() : "";

  if (!cafeId || cafeId.length > 100 || !cafeName || cafeName.length > 200) {
    return NextResponse.json({ error: "Missing cafe" }, { status: 400 });
  }
  if (!REASONS.has(reason)) {
    return NextResponse.json({ error: "Pick a reason" }, { status: 400 });
  }
  if (note.length > MAX_NOTE) {
    return NextResponse.json({ error: `Keep the note under ${MAX_NOTE} characters` }, { status: 400 });
  }

  const { error } = await supabase.from("cafe_reports").insert({
    cafe_id: cafeId,
    cafe_name: cafeName,
    reason,
    note: note || null,
  });
  if (error) {
    console.error("report insert failed:", error);
    return NextResponse.json({ error: "Could not send the report" }, { status: 500 });
  }
  return NextResponse.json({ ok: true }, { status: 201 });
}
