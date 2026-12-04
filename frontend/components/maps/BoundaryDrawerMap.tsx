"use client";

import React, { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import { LocateFixed, Navigation, RotateCcw, Search, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { locateUser } from "@/lib/location";

interface BoundaryDrawerMapProps {
  onPolygonChange: (geojsonString: string) => void;
  initialCenter?: [number, number];
}

interface GeocodeSuggestion {
  display_name: string;
  lat: string;
  lon: string;
}

export function BoundaryDrawerMap({
  onPolygonChange,
  initialCenter = [77.209, 28.6139],
}: BoundaryDrawerMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [mapReady, setMapReady] = useState(false);
  const [vertices, setVertices] = useState<[number, number][]>([]);

  const [searchQuery, setSearchQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [locatingGps, setLocatingGps] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [gpsStatus, setGpsStatus] = useState<string | null>(null);
  const [suggestions, setSuggestions] = useState<GeocodeSuggestion[]>([]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: {
        version: 8,
        sources: {
          basemap: {
            type: "raster",
            tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
            tileSize: 256,
            attribution: "Esri World Imagery",
          },
        },
        layers: [{ id: "basemap", type: "raster", source: "basemap" }],
      },
      center: initialCenter,
      zoom: 13.0,
    });

    map.addControl(new maplibregl.NavigationControl(), "top-right");
    map.getCanvas().style.cursor = "crosshair";

    map.on("load", () => setMapReady(true));
    map.on("click", (e) => {
      const pt: [number, number] = [Number(e.lngLat.lng.toFixed(6)), Number(e.lngLat.lat.toFixed(6))];
      setVertices((prev) => [...prev, pt]);
    });

    mapRef.current = map;
    const handleUseMyGps = async () => {
    setLocatingGps(true);
    setSearchError(null);
    setGpsStatus(null);
    await locateUser(mapRef.current, {
      onSuccess: (data) => {
        const place = data.reverse_geocode?.locality || data.reverse_geocode?.region || "Current GPS";
        const acc = data.accuracy_m != null ? ` (±${Math.round(data.accuracy_m)}m)` : "";
        setGpsStatus(`${place}: ${data.latitude.toFixed(5)}°, ${data.longitude.toFixed(5)}°${acc}`);
      },
      onError: (msg) => {
        setSearchError(msg);
      },
    });
    setLocatingGps(false);
  };

  return () => {
      map.remove();
      mapRef.current = null;
      setMapReady(false);
    };
  }, []);

  useEffect(() => {
    if (vertices.length >= 3) {
      const closedRing = [...vertices, vertices[0]];
      const polygon = {
        type: "Polygon",
        coordinates: [closedRing],
      };
      onPolygonChange(JSON.stringify(polygon, null, 2));
    }
  }, [vertices, onPolygonChange]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const features: GeoJSON.Feature[] = [];
    if (vertices.length >= 3) {
      features.push({
        type: "Feature",
        properties: {},
        geometry: {
          type: "Polygon",
          coordinates: [[...vertices, vertices[0]]],
        },
      });
    } else if (vertices.length >= 2) {
      features.push({
        type: "Feature",
        properties: {},
        geometry: {
          type: "LineString",
          coordinates: vertices,
        },
      });
    }

    for (const v of vertices) {
      features.push({
        type: "Feature",
        properties: {},
        geometry: { type: "Point", coordinates: v },
      });
    }

    const fc: GeoJSON.FeatureCollection = { type: "FeatureCollection", features };
    const existing = map.getSource("draw-source") as maplibregl.GeoJSONSource | undefined;
    if (existing) {
      existing.setData(fc);
    } else {
      map.addSource("draw-source", { type: "geojson", data: fc });
      map.addLayer({
        id: "draw-fill",
        type: "fill",
        source: "draw-source",
        filter: ["==", "$type", "Polygon"],
        paint: { "fill-color": "#10B981", "fill-opacity": 0.25 },
      });
      map.addLayer({
        id: "draw-line",
        type: "line",
        source: "draw-source",
        paint: { "line-color": "#FDE047", "line-width": 2.5 },
      });
      map.addLayer({
        id: "draw-points",
        type: "circle",
        source: "draw-source",
        filter: ["==", "$type", "Point"],
        paint: {
          "circle-radius": 5,
          "circle-color": "#FDE047",
          "circle-stroke-width": 1.5,
          "circle-stroke-color": "#0B1F16",
        },
      });
    }
  }, [vertices, mapReady]);

  const handleLocationSearch = async () => {
    const q = searchQuery.trim();
    if (!q) return;
    setSearchError(null);
    setSuggestions([]);

    const coordMatch = q.match(/^\s*(-?\d+(?:\.\d+)?)\s*[,\s]\s*(-?\d+(?:\.\d+)?)\s*$/);
    if (coordMatch) {
      const lat = Number(coordMatch[1]);
      const lon = Number(coordMatch[2]);
      if (lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180) {
        mapRef.current?.flyTo({ center: [lon, lat], zoom: 14.5, duration: 800 });
        return;
      }
    }

    setSearching(true);
    try {
      const url = `https://nominatim.openstreetmap.org/search?format=json&limit=4&q=${encodeURIComponent(q)}`;
      const res = await fetch(url, { headers: { Accept: "application/json" } });
      if (!res.ok) throw new Error("Location lookup failed");
      const results = (await res.json()) as GeocodeSuggestion[];
      if (!results.length) {
        setSearchError("No matching location found. Try a nearby town or 'lat, lon'.");
      } else if (results.length === 1) {
        mapRef.current?.flyTo({
          center: [Number(results[0].lon), Number(results[0].lat)],
          zoom: 14,
          duration: 800,
        });
      } else {
        setSuggestions(results);
      }
    } catch {
      setSearchError("Geocoding service unavailable. Enter coordinates as 'lat, lon' to jump.");
    } finally {
      setSearching(false);
    }
  };

  const handleUseMyGps = async () => {
    setLocatingGps(true);
    setSearchError(null);
    setGpsStatus(null);
    await locateUser(mapRef.current, {
      onSuccess: (data) => {
        const place = data.reverse_geocode?.locality || data.reverse_geocode?.region || "Current GPS";
        const acc = data.accuracy_m != null ? ` (±${Math.round(data.accuracy_m)}m)` : "";
        setGpsStatus(`${place}: ${data.latitude.toFixed(5)}°, ${data.longitude.toFixed(5)}°${acc}`);
      },
      onError: (msg) => {
        setSearchError(msg);
      },
    });
    setLocatingGps(false);
  };

  return (
    <div className="space-y-2">
      <div className="relative flex gap-1.5">
        <div className="relative flex-1">
          <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
          <Input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                handleLocationSearch();
              }
            }}
            placeholder="Search village, district, country or 'lat, lon'..."
            className="h-8 pl-8 text-xs"
          />
        </div>
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="h-8 px-2.5 text-xs"
          disabled={searching}
          onClick={handleLocationSearch}
        >
          <LocateFixed className="mr-1 h-3.5 w-3.5" /> {searching ? "..." : "Locate"}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="h-8 px-2.5 text-xs"
          disabled={locatingGps}
          onClick={handleUseMyGps}
          title="Center map on your device GPS location"
        >
          <Navigation className="mr-1 h-3.5 w-3.5" /> {locatingGps ? "..." : "My GPS"}
        </Button>
      </div>

      {gpsStatus && <p className="text-[11px] font-medium text-canopy-700">{gpsStatus}</p>}
      {searchError && <p className="text-[11px] text-amber-700">{searchError}</p>}

      {suggestions.length > 0 && (
        <div className="max-h-32 overflow-y-auto rounded-lg border border-border bg-white p-1 text-xs shadow-sm">
          {suggestions.map((s, idx) => (
            <button
              key={idx}
              type="button"
              className="block w-full truncate rounded px-2 py-1.5 text-left hover:bg-canopy-50"
              onClick={() => {
                mapRef.current?.flyTo({ center: [Number(s.lon), Number(s.lat)], zoom: 14, duration: 800 });
                setSuggestions([]);
              }}
            >
              {s.display_name}
            </button>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="text-muted-foreground">
          Click on the map to place polygon vertices ({vertices.length} placed{vertices.length < 3 ? ", need >= 3" : " — AOI ready"}).
        </span>
        <div className="flex gap-1.5">
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="h-7 px-2 text-[11px]"
            disabled={vertices.length === 0}
            onClick={() => setVertices((prev) => prev.slice(0, -1))}
          >
            <RotateCcw className="mr-1 h-3 w-3" /> Undo
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="h-7 px-2 text-[11px]"
            disabled={vertices.length === 0}
            onClick={() => setVertices([])}
          >
            <Trash2 className="mr-1 h-3 w-3" /> Clear
          </Button>
        </div>
      </div>
      <div ref={containerRef} className="h-56 w-full overflow-hidden rounded-lg border border-border bg-canopy-950" />
    </div>
  );
}
