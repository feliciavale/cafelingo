"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { Map as MLMap, GeoJSONSource, MapLayerMouseEvent } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { Cafe } from "@/lib/supabase";

// Bundaran HI as the default starting point
const DEFAULT_CENTER: [number, number] = [106.823, -6.195];
const INK = "#7f2503";

function formatDistance(m: number) {
  return m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(1)} km`;
}

function toGeoJSON(cafes: Cafe[]) {
  return {
    type: "FeatureCollection" as const,
    features: cafes.map((c) => ({
      type: "Feature" as const,
      geometry: { type: "Point" as const, coordinates: [c.lng, c.lat] },
      properties: { id: c.id, name: c.name },
    })),
  };
}

export default function CafeMap() {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const [cafes, setCafes] = useState<Cafe[]>([]);
  const [radius, setRadius] = useState(2000);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const loadCafes = useCallback(
    async (lng: number, lat: number) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetch(`/api/cafes/nearby?lat=${lat}&lng=${lng}&radius=${radius}&limit=150`);
        const json = await res.json();
        if (!res.ok) throw new Error(json.error ?? "Request failed");
        setCafes(json.cafes);
        const src = mapRef.current?.getSource("cafes") as GeoJSONSource | undefined;
        src?.setData(toGeoJSON(json.cafes));
      } catch (e) {
        setError(e instanceof Error ? e.message : "Something went wrong");
      } finally {
        setLoading(false);
      }
    },
    [radius],
  );

  // Create the map once
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const maplibregl = await import("maplibre-gl");
      if (cancelled || !containerRef.current) return;

      // Next.js bundling breaks MapLibre's default worker path,
      // so load the worker from /public instead (copied by scripts/copy-maplibre-worker.mjs)
      maplibregl.setWorkerUrl("/maplibre-gl-worker.mjs");

      const map = new maplibregl.Map({
        container: containerRef.current,
        // Free OpenStreetMap-based tiles, no API key needed
        style: "https://tiles.openfreemap.org/styles/liberty",
        center: DEFAULT_CENTER,
        zoom: 14,
      });
      mapRef.current = map;
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

      map.on("load", () => {
        map.addSource("cafes", { type: "geojson", data: toGeoJSON([]) });
        map.addLayer({
          id: "cafes",
          type: "circle",
          source: "cafes",
          paint: {
            "circle-radius": 7,
            "circle-color": INK,
            "circle-stroke-width": 2,
            "circle-stroke-color": "#f5f4f2",
          },
        });
        map.on("click", "cafes", (e: MapLayerMouseEvent) => {
          const id = e.features?.[0]?.properties?.id as string | undefined;
          if (id) setSelectedId(id);
        });
        map.on("mouseenter", "cafes", () => (map.getCanvas().style.cursor = "pointer"));
        map.on("mouseleave", "cafes", () => (map.getCanvas().style.cursor = ""));
      });
    })();
    return () => {
      cancelled = true;
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, []);

  // First load once the map is ready
  useEffect(() => {
    const map = mapRef.current;
    const go = () => {
      const c = mapRef.current!.getCenter();
      loadCafes(c.lng, c.lat);
    };
    if (map?.loaded() && map.getSource("cafes")) {
      go();
      return;
    }
    const t = setInterval(() => {
      if (mapRef.current?.getSource("cafes")) {
        clearInterval(t);
        go();
      }
    }, 200);
    return () => clearInterval(t);
  }, [loadCafes]);

  const searchHere = () => {
    const c = mapRef.current?.getCenter();
    if (c) loadCafes(c.lng, c.lat);
  };

  const useMyLocation = () => {
    if (!navigator.geolocation) {
      setError("Your browser doesn't support location");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const { longitude, latitude } = pos.coords;
        mapRef.current?.flyTo({ center: [longitude, latitude], zoom: 15 });
        loadCafes(longitude, latitude);
      },
      () => setError("Couldn't get your location. Check the browser permission."),
    );
  };

  const selectCafe = (cafe: Cafe) => {
    setSelectedId(cafe.id);
    mapRef.current?.flyTo({ center: [cafe.lng, cafe.lat], zoom: 17 });
  };

  const selected = cafes.find((c) => c.id === selectedId) ?? null;

  return (
    <div className="flex flex-1 min-h-0 flex-col md:flex-row">
      {/* Sidebar */}
      <aside className="order-2 md:order-1 w-full md:w-96 shrink-0 border-t md:border-t-0 md:border-r border-[#e4ded3] bg-[#f5f4f2] flex flex-col min-h-0 max-h-[45vh] md:max-h-none">
        <div className="p-4 space-y-3 border-b border-[#e4ded3]">
          <div className="flex gap-2">
            <button
              onClick={useMyLocation}
              className="flex-1 rounded-full bg-[#7f2503] px-4 py-2 text-sm font-semibold text-[#f5f4f2] hover:opacity-90"
            >
              Use my location
            </button>
            <button
              onClick={searchHere}
              className="flex-1 rounded-full border border-[#7f2503] px-4 py-2 text-sm font-semibold text-[#7f2503] hover:bg-[#efece5]"
            >
              Search this area
            </button>
          </div>
          <label className="flex items-center justify-between text-sm text-[#5a3a2a]">
            Radius
            <select
              value={radius}
              onChange={(e) => setRadius(Number(e.target.value))}
              className="rounded-md border border-[#d9d1c4] bg-white px-2 py-1"
            >
              <option value={500}>500 m</option>
              <option value={1000}>1 km</option>
              <option value={2000}>2 km</option>
              <option value={5000}>5 km</option>
            </select>
          </label>
          <p className="text-xs text-[#8a7566]">
            {loading ? "Looking for cafes…" : error ? error : `${cafes.length} cafes found`}
          </p>
        </div>

        <ul className="flex-1 overflow-y-auto">
          {cafes.map((cafe) => (
            <li key={cafe.id}>
              <button
                onClick={() => selectCafe(cafe)}
                className={`w-full text-left px-4 py-3 border-b border-[#ece6dc] hover:bg-[#efece5] ${
                  cafe.id === selectedId ? "bg-[#efece5]" : ""
                }`}
              >
                <div className="flex justify-between gap-2">
                  <span className="font-semibold text-[#3b2418]">{cafe.name}</span>
                  <span className="shrink-0 text-xs text-[#8a7566]">{formatDistance(cafe.distance_m)}</span>
                </div>
                <div className="text-xs text-[#8a7566] truncate">
                  {[cafe.brand, cafe.address].filter(Boolean).join(" · ") || cafe.category?.replace(/_/g, " ")}
                </div>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      {/* Map */}
      <div className="order-1 md:order-2 relative flex-1 min-h-[55vh] md:min-h-0">
        {/* MapLibre's CSS forces position:relative on the map element, so wrap it */}
        <div className="absolute inset-0">
          <div ref={containerRef} className="h-full w-full" />
        </div>
        {selected && (
          <div className="absolute left-3 right-3 bottom-10 md:left-auto md:w-80 rounded-2xl bg-[#f5f4f2] p-4 shadow-lg border border-[#e4ded3]">
            <button
              onClick={() => setSelectedId(null)}
              className="absolute right-3 top-2 text-[#8a7566] hover:text-[#7f2503]"
              aria-label="Close"
            >
              ×
            </button>
            <h2 className="pr-6 text-lg font-bold text-[#3b2418]">{selected.name}</h2>
            <p className="text-sm text-[#8a7566]">
              {formatDistance(selected.distance_m)} away
              {selected.category ? ` · ${selected.category.replace(/_/g, " ")}` : ""}
            </p>
            {selected.address && <p className="mt-2 text-sm text-[#5a3a2a]">{selected.address}</p>}
            <div className="mt-3 flex gap-2">
              <a
                href={`https://www.google.com/maps/dir/?api=1&destination=${selected.lat},${selected.lng}`}
                target="_blank"
                rel="noreferrer"
                className="rounded-full bg-[#7f2503] px-3 py-1.5 text-xs font-semibold text-[#f5f4f2]"
              >
                Directions
              </a>
              {selected.instagram && (
                <a
                  href={selected.instagram}
                  target="_blank"
                  rel="noreferrer"
                  className="rounded-full border border-[#7f2503] px-3 py-1.5 text-xs font-semibold text-[#7f2503]"
                >
                  Instagram
                </a>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
