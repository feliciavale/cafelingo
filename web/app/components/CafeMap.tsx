"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { Map as MLMap, GeoJSONSource, MapLayerMouseEvent } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { Cafe } from "@/lib/supabase";
import type { Place } from "@/app/api/geocode/route";
import LocationSearch from "@/app/components/LocationSearch";
import ReportProblem from "@/app/components/ReportProblem";
import Link from "next/link";

// Bundaran HI as the default starting point
const DEFAULT_CENTER: [number, number] = [106.823, -6.195];
const INK = "#7f2503";
const MAX_RESULTS = 150;

function formatDistance(m: number) {
  return m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(1)} km`;
}

// Directions always go to the cafe's exact pin. Searching Google by name and address
// can open a different branch of a chain (e.g. another "Gulu Gulu" across the city).
// Google may label the destination with a street or a shop next door; the route
// still ends at this cafe's location.
function directionsUrl(cafe: Cafe) {
  return `https://www.google.com/maps/dir/?api=1&destination=${cafe.lat},${cafe.lng}`;
}

type AreaGeometry = { type: "MultiPolygon"; coordinates: number[][][][] };

const EMPTY = { type: "FeatureCollection" as const, features: [] };

function areaBounds(area: AreaGeometry): [[number, number], [number, number]] {
  const pts = area.coordinates.flat(2);
  const lngs = pts.map((p) => p[0]);
  const lats = pts.map((p) => p[1]);
  return [
    [Math.min(...lngs), Math.min(...lats)],
    [Math.max(...lngs), Math.max(...lats)],
  ];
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
  const [placeLabel, setPlaceLabel] = useState("Bundaran HI");
  // Set when showing a whole area (e.g. all of Tanjung Duren) instead of a radius
  const [areaTotal, setAreaTotal] = useState<number | null>(null);
  // Changing this empties the search box (used when the results are no longer for the searched place)
  const [searchKey, setSearchKey] = useState(0);

  const showCafes = (list: Cafe[]) => {
    setCafes(list);
    const src = mapRef.current?.getSource("cafes") as GeoJSONSource | undefined;
    src?.setData(toGeoJSON(list));
  };

  const showOutline = (area: AreaGeometry | null) => {
    const src = mapRef.current?.getSource("area") as GeoJSONSource | undefined;
    src?.setData(area ? { type: "Feature", geometry: area, properties: {} } : EMPTY);
  };

  const loadCafes = useCallback(
    async (lng: number, lat: number) => {
      setLoading(true);
      setError(null);
      setAreaTotal(null);
      showOutline(null);
      try {
        const res = await fetch(`/api/cafes/nearby?lat=${lat}&lng=${lng}&radius=${radius}&limit=${MAX_RESULTS}`);
        const json = await res.json();
        if (!res.ok) throw new Error(json.error ?? "Request failed");
        showCafes(json.cafes);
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

      // The free map style is missing a few small icons (ATM, gate...).
      // Give MapLibre an empty image for those instead of logging warnings.
      map.setMissingStyleImageResolver((id) => {
        if (!map.hasImage(id)) {
          map.addImage(id, { width: 1, height: 1, data: new Uint8Array(4) });
        }
      });

      map.on("load", () => {
        // Outline of a whole area (drawn under the cafe dots)
        map.addSource("area", { type: "geojson", data: EMPTY });
        map.addLayer({
          id: "area-fill",
          type: "fill",
          source: "area",
          paint: { "fill-color": INK, "fill-opacity": 0.06 },
        });
        map.addLayer({
          id: "area-line",
          type: "line",
          source: "area",
          paint: { "line-color": INK, "line-width": 2, "line-dasharray": [2, 1] },
        });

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
    if (c) {
      setPlaceLabel("this area");
      setSearchKey((k) => k + 1);
      loadCafes(c.lng, c.lat);
    }
  };

  // Every cafe inside an official area, e.g. Tanjung Duren Utara + Selatan
  const loadArea = async (place: Place) => {
    setLoading(true);
    setError(null);
    try {
      const ids = place.areaIds!.join(",");
      const res = await fetch(`/api/cafes/in-area?ids=${ids}&lat=${place.lat}&lng=${place.lng}`);
      const json = await res.json();
      if (!res.ok) throw new Error(json.error ?? "Request failed");
      showCafes(json.cafes);
      setAreaTotal(json.total);
      showOutline(json.area);
      mapRef.current?.fitBounds(areaBounds(json.area), { padding: 40, maxZoom: 16 });
    } catch (e) {
      // Fall back to a normal radius search around the place
      setError(e instanceof Error ? `${e.message}. Showing cafes nearby instead.` : "Something went wrong");
      mapRef.current?.flyTo({ center: [place.lng, place.lat], zoom: 15 });
      await loadCafes(place.lng, place.lat);
    } finally {
      setLoading(false);
    }
  };

  const goToPlace = (place: Place) => {
    setSelectedId(null);
    setPlaceLabel(place.name);
    if (place.areaIds?.length) {
      loadArea(place);
      return;
    }
    mapRef.current?.flyTo({ center: [place.lng, place.lat], zoom: 15 });
    loadCafes(place.lng, place.lat);
  };

  const useMyLocation = () => {
    if (!navigator.geolocation) {
      setError("Your browser doesn't support location");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const { longitude, latitude } = pos.coords;
        setPlaceLabel("you");
        setSearchKey((k) => k + 1);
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
  const inArea = areaTotal !== null;

  const statusText = () => {
    if (loading) return "Looking for cafes…";
    if (error) return error;
    const plural = (n: number) => `${n} ${n === 1 ? "cafe" : "cafes"}`;
    if (inArea) {
      return cafes.length < areaTotal
        ? `${plural(areaTotal)} in ${placeLabel}. Showing the ${cafes.length} closest to the middle of the area.`
        : `${plural(areaTotal)} in ${placeLabel}`;
    }
    return cafes.length >= MAX_RESULTS
      ? `Showing the ${MAX_RESULTS} nearest cafes to ${placeLabel}. Pick a smaller radius to narrow it down.`
      : `${plural(cafes.length)} near ${placeLabel}`;
  };

  return (
    <div className="flex flex-1 min-h-0 flex-col md:flex-row">
      {/* Sidebar */}
      <aside className="order-2 md:order-1 flex-[2] md:flex-none w-full md:w-96 shrink-0 border-t md:border-t-0 md:border-r border-[#e4ded3] bg-[#f5f4f2] flex flex-col min-h-0 overflow-y-auto md:overflow-hidden">
        <div className="p-4 space-y-3 border-b border-[#e4ded3]">
          <LocationSearch key={searchKey} onSelect={goToPlace} />
          <div className="flex gap-2">
            <button
              onClick={useMyLocation}
              className="flex-1 rounded-md bg-[#7f2503] px-4 py-2 text-sm font-semibold text-[#f5f4f2] hover:opacity-90"
            >
              Use my location
            </button>
            <button
              onClick={searchHere}
              className="flex-1 rounded-md border border-[#7f2503] px-4 py-2 text-sm font-semibold text-[#7f2503] hover:bg-[#efece5]"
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
          <p className="text-xs text-[#8a7566]">{statusText()}</p>
        </div>

        <ul className="md:flex-1 md:overflow-y-auto">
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
                  {!inArea && (
                    <span className="shrink-0 text-xs text-[#8a7566]">{formatDistance(cafe.distance_m)}</span>
                  )}
                </div>
                <div className="text-xs text-[#8a7566] truncate">
                  {[cafe.brand, cafe.address].filter(Boolean).join(" · ") || cafe.category?.replace(/_/g, " ")}
                </div>
              </button>
            </li>
          ))}
        </ul>
        <p className="border-t border-[#e4ded3] px-4 py-2 text-[11px] text-[#8a7566]">
          Cafe data from Overture Maps Foundation. Map data from OpenStreetMap contributors.{" "}
          <Link href="/privacy" className="underline underline-offset-2 hover:text-[#7f2503]">
            Privacy
          </Link>
        </p>
      </aside>

      {/* Map */}
      <div className="order-1 md:order-2 relative flex-[3] md:flex-1 min-h-0">
        {/* MapLibre's CSS forces position:relative on the map element, so wrap it */}
        <div className="absolute inset-0">
          <div ref={containerRef} className="h-full w-full" />
        </div>
        {selected && (
          <div className="absolute left-3 right-3 bottom-10 md:left-auto md:w-80 max-h-[calc(100%-3.5rem)] overflow-y-auto rounded-lg bg-[#f5f4f2] p-4 shadow-lg border border-[#e4ded3]">
            <button
              onClick={() => setSelectedId(null)}
              className="absolute right-3 top-2 text-[#8a7566] hover:text-[#7f2503]"
              aria-label="Close"
            >
              ×
            </button>
            <h2 className="pr-6 text-lg font-bold text-[#3b2418]">{selected.name}</h2>
            <p className="text-sm text-[#8a7566]">
              {[
                inArea ? null : `${formatDistance(selected.distance_m)} away`,
                selected.category?.replace(/_/g, " "),
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
            {selected.address ? (
              <p className="mt-2 text-sm text-[#5a3a2a]">{selected.address}</p>
            ) : (
              <p className="mt-2 text-xs text-[#8a7566]">
                No street address on file.
              </p>
            )}
            {selected.verified && (
              <p className="mt-1 text-xs text-[#8a7566]">Location confirmed on OpenStreetMap.</p>
            )}
            <div className="mt-3 flex gap-2">
              <a
                href={directionsUrl(selected)}
                target="_blank"
                rel="noreferrer"
                className="rounded-md bg-[#7f2503] px-3 py-1.5 text-xs font-semibold text-[#f5f4f2]"
              >
                Directions
              </a>
              {selected.instagram && (
                <a
                  href={selected.instagram}
                  target="_blank"
                  rel="noreferrer"
                  className="rounded-md border border-[#7f2503] px-3 py-1.5 text-xs font-semibold text-[#7f2503]"
                >
                  Instagram
                </a>
              )}
            </div>
            {/* key resets the form when another cafe is opened */}
            <ReportProblem key={selected.id} cafeId={selected.id} cafeName={selected.name} />
          </div>
        )}
      </div>
    </div>
  );
}
