"use client";

import { useEffect, useRef, useState } from "react";
import type { Place } from "@/app/api/geocode/route";

// Quick picks. Each point is the middle of the cafes on that street or estate
// (Kemang Raya, Jl. Senopati, Green Ville, PIK, Jl. Margonda) or the centre of the
// official area outline (Alam Sutera, BSD City, Kelapa Gading). Searching by name
// is not used here, because "Kemang" would also match Kemang in Bogor.
const QUICK_AREAS: Place[] = [
  { id: "quick-senopati", name: "Senopati", label: "Senopati", lat: -6.2308, lng: 106.8082 },
  { id: "quick-kemang", name: "Kemang", label: "Kemang", lat: -6.2598, lng: 106.8153 },
  { id: "quick-greenville", name: "Greenville", label: "Greenville", lat: -6.171, lng: 106.7761 },
  { id: "quick-alam-sutera", name: "Alam Sutera", label: "Alam Sutera", lat: -6.2418, lng: 106.6566 },
  { id: "quick-bsd", name: "BSD City", label: "BSD City", lat: -6.3022, lng: 106.6479 },
  { id: "quick-pik", name: "PIK", label: "Pantai Indah Kapuk", lat: -6.1066, lng: 106.7411 },
  { id: "quick-kelapa-gading", name: "Kelapa Gading", label: "Kelapa Gading", lat: -6.1603, lng: 106.9024 },
  { id: "quick-margonda", name: "Margonda, Depok", label: "Margonda, Depok", lat: -6.3729, lng: 106.8324 },
];

async function geocode(q: string): Promise<Place[]> {
  const res = await fetch(`/api/geocode?q=${encodeURIComponent(q)}`);
  const json = await res.json();
  if (!res.ok) throw new Error(json.error ?? "Search failed");
  return json.places;
}

type Props = {
  onSelect: (place: Place) => void;
};

export default function LocationSearch({ onSelect }: Props) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  // Set when we fill the box ourselves, so it doesn't search again
  const skipSearch = useRef(false);

  // Search as you type (waits until you stop typing for a moment)
  useEffect(() => {
    if (skipSearch.current) {
      skipSearch.current = false;
      return;
    }
    if (query.trim().length < 2) return;
    const t = setTimeout(async () => {
      setBusy(true);
      setError(null);
      try {
        setResults(await geocode(query));
        setOpen(true);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Search failed");
      } finally {
        setBusy(false);
      }
    }, 400);
    return () => clearTimeout(t);
  }, [query]);

  // Close the dropdown when clicking elsewhere
  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (!boxRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const choose = (place: Place) => {
    if (place.name !== query) {
      skipSearch.current = true;
      setQuery(place.name);
    }
    setOpen(false);
    onSelect(place);
  };

  const quickPick = (place: Place) => {
    setError(null);
    choose(place);
  };

  return (
    <div ref={boxRef} className="space-y-2">
      <div className="relative">
        <input
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            if (e.target.value.trim().length < 2) {
              setResults([]);
              setOpen(false);
            }
          }}
          onFocus={() => results.length && setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && results[0]) choose(results[0]);
            if (e.key === "Escape") setOpen(false);
          }}
          placeholder="Search an area, e.g. Alam Sutera"
          className="w-full rounded-md border border-[#d9d1c4] bg-white px-4 py-2 pr-10 text-base md:text-sm text-[#3b2418] placeholder:text-[#b3a396] outline-none focus:border-[#7f2503]"
        />
        {busy && (
          <span className="absolute right-4 top-1/2 -translate-y-1/2 text-xs text-[#8a7566]">…</span>
        )}
        {open && results.length > 0 && (
          <ul className="absolute z-20 mt-1 w-full overflow-hidden rounded-xl border border-[#e4ded3] bg-white shadow-lg">
            {results.map((p) => (
              <li key={p.id}>
                <button
                  onClick={() => choose(p)}
                  className="w-full px-4 py-2 text-left text-sm text-[#3b2418] hover:bg-[#efece5]"
                >
                  <span className="font-semibold">{p.name}</span>
                  <span className="block truncate text-xs text-[#8a7566]">{p.label}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="-mx-4 flex gap-1.5 overflow-x-auto px-4 pb-1 md:mx-0 md:flex-wrap md:overflow-visible md:px-0 md:pb-0">
        {QUICK_AREAS.map((area) => (
          <button
            key={area.id}
            onClick={() => quickPick(area)}
            className="shrink-0 whitespace-nowrap rounded-md bg-[#efece5] px-3 py-1 text-xs font-semibold text-[#7f2503] hover:bg-[#e4ded3]"
          >
            {area.name}
          </button>
        ))}
      </div>
      {error && <p className="text-xs text-[#b0412a]">{error}</p>}
    </div>
  );
}
