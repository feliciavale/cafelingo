import { createClient } from "@supabase/supabase-js";

const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

if (!url || !key) {
  throw new Error(
    "Missing NEXT_PUBLIC_SUPABASE_URL or NEXT_PUBLIC_SUPABASE_ANON_KEY in .env.local",
  );
}

// Uses the publishable (anon) key, so it can only read what RLS allows.
export const supabase = createClient(url, key, {
  auth: { persistSession: false },
});

export type Cafe = {
  id: string;
  name: string;
  category: string | null;
  brand: string | null;
  address: string | null;
  lat: number;
  lng: number;
  confidence: number | null;
  instagram: string | null;
  /** Also found in OpenStreetMap (or added from it) */
  verified: boolean;
  /** "overture" or "osm" */
  source: string;
  distance_m: number;
};
