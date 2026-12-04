"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import { Layers, Loader2, LocateFixed, Maximize2 } from "lucide-react";
import { BACKEND_ORIGIN, resolveOverlayUrl } from "@/lib/api";
import { locateUser } from "@/lib/location";
import type {
  AgriculturalField,
  GeoJsonPolygon,
  LocationDetectResponse,
  NDVIResult,
  SatelliteImage,
  SegmentationResult,
} from "@/types/api";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

type BasemapId = "satellite" | "osm" | "light";

const BASEMAP_TILES: Record<
  BasemapId,
  { label: string; tiles: string[]; attribution: string; minzoom: number; maxzoom: number }
> = {
  satellite: {
    label: "Satellite Imagery",
    tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
    attribution: "Esri World Imagery",
    minzoom: 0,
    maxzoom: 17,
  },
  osm: {
    label: "OpenStreetMap",
    tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
    attribution: "OpenStreetMap contributors",
    minzoom: 0,
    maxzoom: 19,
  },
  light: {
    label: "Carto Light",
    tiles: ["https://basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png"],
    attribution: "CARTO / OpenStreetMap",
    minzoom: 0,
    maxzoom: 20,
  },
};

function findFirstExistingLayer(map: maplibregl.Map, candidates: string[]): string | undefined {
  return candidates.find((id) => Boolean(map.getLayer(id)));
}

interface GeospatialMapProps {
  fields: AgriculturalField[];
  selectedFieldId: string | null;
  onSelectField: (fieldId: string) => void;
  satelliteImage?: SatelliteImage | null;
  ndviResult: NDVIResult | null;
  segmentationResult: SegmentationResult | null;
  heightClass?: string;
}

function pointInRing(lon: number, lat: number, ring: number[][]): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0];
    const yi = ring[i][1];
    const xj = ring[j][0];
    const yj = ring[j][1];
    const intersect = yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function pointInGeoJsonPolygon(lon: number, lat: number, geom: GeoJsonPolygon | null | undefined): boolean {
  if (!geom) return false;
  if (geom.type === "Polygon") {
    const coords = geom.coordinates as number[][][];
    return coords.length > 0 && pointInRing(lon, lat, coords[0]);
  }
  if (geom.type === "MultiPolygon") {
    const polys = geom.coordinates as number[][][][];
    return polys.some((poly) => poly.length > 0 && pointInRing(lon, lat, poly[0]));
  }
  return false;
}

function getBoundsArray(geom: GeoJsonPolygon | null | undefined): number[] | null {
  if (!geom) return null;
  const pts: number[][] = [];
  if (geom.type === "Polygon") {
    for (const r of geom.coordinates as number[][][]) pts.push(...r);
  } else if (geom.type === "MultiPolygon") {
    for (const p of geom.coordinates as number[][][][]) for (const r of p) pts.push(...r);
  }
  if (!pts.length) return null;
  let minLon = Infinity, minLat = Infinity, maxLon = -Infinity, maxLat = -Infinity;
  for (const [lon, lat] of pts) {
    if (lon < minLon) minLon = lon;
    if (lat < minLat) minLat = lat;
    if (lon > maxLon) maxLon = lon;
    if (lat > maxLat) maxLat = lat;
  }
  return [minLon, minLat, maxLon, maxLat];
}

function getPolygonCenter(field: AgriculturalField): [number, number] {
  const coords = field.boundary.coordinates as number[][][];
  const ring = coords?.[0] || [];
  if (!ring.length) return [73.77, 19.99];
  let sumLon = 0;
  let sumLat = 0;
  for (const pt of ring) {
    sumLon += pt[0];
    sumLat += pt[1];
  }
  return [sumLon / ring.length, sumLat / ring.length];
}

export function GeospatialMap({
  fields,
  selectedFieldId,
  onSelectField,
  satelliteImage = null,
  ndviResult,
  segmentationResult,
  heightClass = "h-[600px]",
}: GeospatialMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const popupRef = useRef<maplibregl.Popup | null>(null);
  const userMarkerRef = useRef<maplibregl.Marker | null>(null);
  const appliedBasemapRef = useRef<BasemapId>("satellite");
  const [mapReady, setMapReady] = useState(false);
  const [tilesLoading, setTilesLoading] = useState(false);
  const [tileError, setTileError] = useState<string | null>(null);

  const [basemap, setBasemap] = useState<BasemapId>("satellite");
  const [showBoundaries, setShowBoundaries] = useState(true);
  const [showComposite, setShowComposite] = useState(false);
  const [compositeMode, setCompositeMode] = useState<"true_color" | "false_color">("false_color");
  const [compositeOpacity, setCompositeOpacity] = useState(0.85);
  const [showNdvi, setShowNdvi] = useState(true);
  const [showSegmentation, setShowSegmentation] = useState(true);
  const [ndviOpacity, setNdviOpacity] = useState(0.78);
  const [segOpacity, setSegOpacity] = useState(0.8);
  const initialFieldsRef = useRef(fields);
  const compositeOpacityRef = useRef(compositeOpacity);
  const ndviOpacityRef = useRef(ndviOpacity);
  const segOpacityRef = useRef(segOpacity);
  compositeOpacityRef.current = compositeOpacity;
  ndviOpacityRef.current = ndviOpacity;
  segOpacityRef.current = segOpacity;
  const [locating, setLocating] = useState(false);
  const [detectedLocation, setDetectedLocation] = useState<LocationDetectResponse | null>(null);
  const [locationError, setLocationError] = useState<string | null>(null);
  const [inspectedPoint, setInspectedPoint] = useState<{
    lon: number;
    lat: number;
    fieldName: string;
    inStressZone: boolean;
  } | null>(null);

  // Initialize MapLibre instance once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const initialCenter: [number, number] = initialFieldsRef.current.length
      ? getPolygonCenter(initialFieldsRef.current[0])
      : [73.771, 19.993];
    const map = new maplibregl.Map({
      container: containerRef.current,
      transformRequest: (url) => {
        if ((BACKEND_ORIGIN && url.startsWith(BACKEND_ORIGIN)) || url.startsWith("/api/")) {
          return { url, credentials: "include" };
        }
        return { url };
      },
      style: {
        version: 8,
        sources: {
          basemap: {
            type: "raster",
            tiles: BASEMAP_TILES.satellite.tiles,
            scheme: "xyz",
            tileSize: 256,
            minzoom: BASEMAP_TILES.satellite.minzoom,
            maxzoom: BASEMAP_TILES.satellite.maxzoom,
            attribution: BASEMAP_TILES.satellite.attribution,
          },
        },
        layers: [{ id: "basemap-layer", type: "raster", source: "basemap" }],
      },
      center: initialCenter,
      zoom: 13.8,
      minZoom: 1,
      maxZoom: 20,
    });

    map.addControl(new maplibregl.NavigationControl(), "top-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");

    map.on("load", () => {
      setMapReady(true);
    });
    map.on("dataloading", () => {
      setTilesLoading(true);
    });
    map.on("idle", () => {
      setTilesLoading(false);
    });
    map.on("error", (ev) => {
      const sourceId = (ev as { sourceId?: string }).sourceId;
      if (sourceId && ["sat-composite-source", "ndvi-overlay-source", "seg-overlay-source"].includes(sourceId)) {
        setTileError("Analytical raster tiles unavailable for this selection. Base imagery remains active.");
      }
    });

    mapRef.current = map;
    return () => {
      popupRef.current?.remove();
      userMarkerRef.current?.remove();
      map.remove();
      mapRef.current = null;
      setMapReady(false);
    };
  }, []);

  // Click-to-inspect coordinates and candidate stress polygons
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    const onMapClick = (e: maplibregl.MapMouseEvent) => {
      const lon = Number(e.lngLat.lng.toFixed(5));
      const lat = Number(e.lngLat.lat.toFixed(5));
      const hitField = fields.find((f) => pointInGeoJsonPolygon(lon, lat, f.boundary));
      if (!hitField) return;
      const inStressZone = pointInGeoJsonPolygon(lon, lat, segmentationResult?.affected_regions_geojson);
      setInspectedPoint({ lon, lat, fieldName: hitField.name, inStressZone });

      popupRef.current?.remove();
      const popupEl = document.createElement("div");
      popupEl.className = "text-xs text-slate-900 space-y-1";
      const title = document.createElement("p");
      title.className = "font-semibold";
      title.textContent = hitField.name;
      const coords = document.createElement("p");
      coords.className = "font-mono text-[11px] text-slate-600";
      coords.textContent = `${lat.toFixed(5)}°, ${lon.toFixed(5)}°`;
      const status = document.createElement("p");
      status.className = inStressZone ? "font-semibold text-orange-700" : "font-medium text-emerald-700";
      status.textContent = inStressZone
        ? "Inside candidate stress zone (screening)"
        : "Normal canopy / outside stress polygon";
      popupEl.append(title, coords, status);

      popupRef.current = new maplibregl.Popup({ closeButton: true, maxWidth: "240px" })
        .setLngLat([lon, lat])
        .setDOMContent(popupEl)
        .addTo(map);
    };

    map.on("click", onMapClick);
    return () => {
      map.off("click", onMapClick);
    };
  }, [fields, segmentationResult?.affected_regions_geojson, mapReady]);

  // Basemap switcher (avoid unnecessary recreation on initial load)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || appliedBasemapRef.current === basemap) return;
    if (map.getLayer("basemap-layer")) map.removeLayer("basemap-layer");
    if (map.getSource("basemap")) map.removeSource("basemap");

    const cfg = BASEMAP_TILES[basemap];
    map.addSource("basemap", {
      type: "raster",
      tiles: cfg.tiles,
      scheme: "xyz",
      tileSize: 256,
      minzoom: cfg.minzoom,
      maxzoom: cfg.maxzoom,
      attribution: cfg.attribution,
    });
    const firstLayerId = map.getStyle().layers?.[0]?.id;
    map.addLayer({ id: "basemap-layer", type: "raster", source: "basemap" }, firstLayerId);
    appliedBasemapRef.current = basemap;
  }, [basemap, mapReady]);

  // Field boundary polygons layer
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    const featureCollection: GeoJSON.FeatureCollection = {
      type: "FeatureCollection",
      features: fields.map((f) => ({
        type: "Feature",
        id: f.id,
        properties: {
          id: f.id,
          name: f.name,
          crop_type: f.crop_type,
          selected: f.id === selectedFieldId,
        },
        geometry: f.boundary as GeoJSON.Geometry,
      })),
    };

    const existingSource = map.getSource("fields-source") as maplibregl.GeoJSONSource | undefined;
    if (existingSource) {
      existingSource.setData(featureCollection);
    } else {
      map.addSource("fields-source", { type: "geojson", data: featureCollection });
      map.addLayer({
        id: "fields-fill",
        type: "fill",
        source: "fields-source",
        paint: {
          "fill-color": ["case", ["get", "selected"], "#10B981", "#2B7253"],
          "fill-opacity": ["case", ["get", "selected"], 0.14, 0.08],
        },
      });
      map.addLayer({
        id: "fields-outline",
        type: "line",
        source: "fields-source",
        paint: {
          "line-color": ["case", ["get", "selected"], "#FDE047", "#A7F3D0"],
          "line-width": ["case", ["get", "selected"], 3, 2],
        },
      });

      map.on("click", "fields-fill", (e) => {
        const fid = e.features?.[0]?.properties?.id;
        if (typeof fid === "string") onSelectField(fid);
      });
      map.on("mouseenter", "fields-fill", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "fields-fill", () => {
        map.getCanvas().style.cursor = "";
      });
    }

    const vis = showBoundaries ? "visible" : "none";
    if (map.getLayer("fields-fill")) map.setLayoutProperty("fields-fill", "visibility", vis);
    if (map.getLayer("fields-outline")) map.setLayoutProperty("fields-outline", "visibility", vis);
  }, [fields, selectedFieldId, showBoundaries, mapReady, onSelectField]);

  // Satellite True-Color / False-Color composite raster overlay (dynamic XYZ tiles with static fallback)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    let cancelled = false;
    let createdBlobUrl: string | null = null;

    const cleanup = () => {
      if (createdBlobUrl) {
        URL.revokeObjectURL(createdBlobUrl);
        createdBlobUrl = null;
      }
      if (!mapRef.current || !map.getStyle()) return;
      if (map.getLayer("sat-composite-layer")) map.removeLayer("sat-composite-layer");
      if (map.getSource("sat-composite-source")) map.removeSource("sat-composite-source");
    };

    const bounds = getBoundsArray(satelliteImage?.bounds_geojson) || ndviResult?.overlay_bounds_json;
    const rawTilePath =
      compositeMode === "false_color"
        ? satelliteImage?.false_color_tile_url ||
          (satelliteImage ? `/api/satellite-images/${satelliteImage.id}/tiles/{z}/{x}/{y}.png?composite=false_color` : null)
        : satelliteImage?.true_color_tile_url ||
          (satelliteImage ? `/api/satellite-images/${satelliteImage.id}/tiles/{z}/{x}/{y}.png?composite=true_color` : null);
    const tileUrl = resolveOverlayUrl(rawTilePath);

    if (!tileUrl || !bounds || bounds.length !== 4 || !showComposite) {
      cleanup();
      return;
    }

    setTileError(null);
    const [minLon, minLat, maxLon, maxLat] = bounds;
    const beforeLayer = findFirstExistingLayer(map, [
      "ndvi-overlay-layer",
      "seg-overlay-layer",
      "fields-fill",
      "fields-outline",
      "seg-vector-outline",
    ]);

    if (tileUrl.includes("{z}")) {
      cleanup();
      map.addSource("sat-composite-source", {
        type: "raster",
        tiles: [tileUrl],
        scheme: "xyz",
        tileSize: 256,
        minzoom: satelliteImage?.tile_minzoom ?? 0,
        maxzoom: satelliteImage?.tile_maxzoom ?? 16,
        bounds: [minLon, minLat, maxLon, maxLat],
      });
      map.addLayer(
        {
          id: "sat-composite-layer",
          type: "raster",
          source: "sat-composite-source",
          paint: { "raster-opacity": compositeOpacityRef.current },
        },
        beforeLayer
      );
      return cleanup;
    }

    fetch(tileUrl, { credentials: "include" })
      .then((res) => (res.ok ? res.blob() : null))
      .then((blob) => {
        if (cancelled || !blob || !mapRef.current) return;
        cleanup();
        const blobUrl = URL.createObjectURL(blob);
        createdBlobUrl = blobUrl;
        map.addSource("sat-composite-source", {
          type: "image",
          url: blobUrl,
          coordinates: [
            [minLon, maxLat],
            [maxLon, maxLat],
            [maxLon, minLat],
            [minLon, minLat],
          ],
        });
        map.addLayer(
          {
            id: "sat-composite-layer",
            type: "raster",
            source: "sat-composite-source",
            paint: { "raster-opacity": compositeOpacityRef.current },
          },
          beforeLayer
        );
      })
      .catch(() => {
        if (!cancelled) setTileError("Unable to load satellite composite layer.");
      });

    return () => {
      cancelled = true;
      cleanup();
    };
  }, [satelliteImage, ndviResult?.overlay_bounds_json, compositeMode, showComposite, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (map && mapReady && map.getLayer("sat-composite-layer")) {
      map.setPaintProperty("sat-composite-layer", "raster-opacity", compositeOpacity);
    }
  }, [compositeOpacity, mapReady]);

  // NDVI heatmap overlay (dynamic XYZ tiles with static fallback)
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    let cancelled = false;
    let createdBlobUrl: string | null = null;

    const cleanup = () => {
      if (createdBlobUrl) {
        URL.revokeObjectURL(createdBlobUrl);
        createdBlobUrl = null;
      }
      if (!mapRef.current || !map.getStyle()) return;
      if (map.getLayer("ndvi-overlay-layer")) map.removeLayer("ndvi-overlay-layer");
      if (map.getSource("ndvi-overlay-source")) map.removeSource("ndvi-overlay-source");
    };

    const bounds = ndviResult?.overlay_bounds_json;
    const rawTileUrl = ndviResult?.is_available
      ? ndviResult.tile_url || resolveOverlayUrl(`/api/ndvi/${ndviResult.id}/tiles/{z}/{x}/{y}.png`)
      : null;
    const resolvedTileUrl = resolveOverlayUrl(rawTileUrl);
    const fallbackUrl = resolveOverlayUrl(ndviResult?.overlay_url || null);
    const activeUrl = resolvedTileUrl || fallbackUrl;

    if (!activeUrl || !bounds || bounds.length !== 4 || !showNdvi || !ndviResult?.is_available) {
      cleanup();
      return;
    }

    setTileError(null);
    const [minLon, minLat, maxLon, maxLat] = bounds;
    const beforeLayer = findFirstExistingLayer(map, [
      "seg-overlay-layer",
      "fields-fill",
      "fields-outline",
      "seg-vector-outline",
    ]);

    if (activeUrl.includes("{z}")) {
      cleanup();
      map.addSource("ndvi-overlay-source", {
        type: "raster",
        tiles: [activeUrl],
        scheme: "xyz",
        tileSize: 256,
        minzoom: ndviResult.tile_minzoom ?? 0,
        maxzoom: ndviResult.tile_maxzoom ?? 16,
        bounds: [minLon, minLat, maxLon, maxLat],
      });
      map.addLayer(
        {
          id: "ndvi-overlay-layer",
          type: "raster",
          source: "ndvi-overlay-source",
          paint: { "raster-opacity": ndviOpacityRef.current },
        },
        beforeLayer
      );
      return cleanup;
    }

    fetch(activeUrl, { credentials: "include" })
      .then((res) => (res.ok ? res.blob() : null))
      .then((blob) => {
        if (cancelled || !blob || !mapRef.current) return;
        cleanup();
        const blobUrl = URL.createObjectURL(blob);
        createdBlobUrl = blobUrl;
        map.addSource("ndvi-overlay-source", {
          type: "image",
          url: blobUrl,
          coordinates: [
            [minLon, maxLat],
            [maxLon, maxLat],
            [maxLon, minLat],
            [minLon, minLat],
          ],
        });
        map.addLayer(
          {
            id: "ndvi-overlay-layer",
            type: "raster",
            source: "ndvi-overlay-source",
            paint: { "raster-opacity": ndviOpacityRef.current },
          },
          beforeLayer
        );
      })
      .catch(() => {
        if (!cancelled) setTileError("Unable to load NDVI heatmap layer.");
      });

    return () => {
      cancelled = true;
      cleanup();
    };
  }, [
    ndviResult?.id,
    ndviResult?.is_available,
    ndviResult?.tile_url,
    ndviResult?.tile_minzoom,
    ndviResult?.tile_maxzoom,
    ndviResult?.overlay_url,
    ndviResult?.overlay_bounds_json,
    showNdvi,
    mapReady,
  ]);

  // Update NDVI opacity live
  useEffect(() => {
    const map = mapRef.current;
    if (map && mapReady && map.getLayer("ndvi-overlay-layer")) {
      map.setPaintProperty("ndvi-overlay-layer", "raster-opacity", ndviOpacity);
    }
  }, [ndviOpacity, mapReady]);

  // Segmentation overlay PNG tiles + vector polygons
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;

    let cancelled = false;
    let createdBlobUrl: string | null = null;

    const cleanup = () => {
      if (createdBlobUrl) {
        URL.revokeObjectURL(createdBlobUrl);
        createdBlobUrl = null;
      }
      if (!mapRef.current || !map.getStyle()) return;
      if (map.getLayer("seg-overlay-layer")) map.removeLayer("seg-overlay-layer");
      if (map.getSource("seg-overlay-source")) map.removeSource("seg-overlay-source");
      if (map.getLayer("seg-vector-outline")) map.removeLayer("seg-vector-outline");
      if (map.getSource("seg-vector-source")) map.removeSource("seg-vector-source");
    };

    const bounds = segmentationResult?.overlay_bounds_json;
    const rawTileUrl = segmentationResult
      ? segmentationResult.tile_url || `/api/segmentation/${segmentationResult.id}/tiles/{z}/{x}/{y}.png`
      : null;
    const activeUrl = resolveOverlayUrl(rawTileUrl) || resolveOverlayUrl(segmentationResult?.overlay_url || null);

    if (!activeUrl || !bounds || bounds.length !== 4 || !showSegmentation || !segmentationResult) {
      cleanup();
      return;
    }

    setTileError(null);
    const [minLon, minLat, maxLon, maxLat] = bounds;
    const beforeLayer = findFirstExistingLayer(map, ["fields-fill", "fields-outline"]);

    const addVectorOverlay = () => {
      if (segmentationResult.affected_regions_geojson && mapRef.current) {
        map.addSource("seg-vector-source", {
          type: "geojson",
          data: {
            type: "Feature",
            properties: {},
            geometry: segmentationResult.affected_regions_geojson as GeoJSON.Geometry,
          },
        });
        map.addLayer({
          id: "seg-vector-outline",
          type: "line",
          source: "seg-vector-source",
          paint: { "line-color": "#F97316", "line-width": 1.8, "line-dasharray": [2, 1] },
        });
      }
    };

    if (activeUrl.includes("{z}")) {
      cleanup();
      map.addSource("seg-overlay-source", {
        type: "raster",
        tiles: [activeUrl],
        scheme: "xyz",
        tileSize: 256,
        minzoom: segmentationResult.tile_minzoom ?? 0,
        maxzoom: segmentationResult.tile_maxzoom ?? 16,
        bounds: [minLon, minLat, maxLon, maxLat],
      });
      map.addLayer(
        {
          id: "seg-overlay-layer",
          type: "raster",
          source: "seg-overlay-source",
          paint: { "raster-opacity": segOpacityRef.current },
        },
        beforeLayer
      );
      addVectorOverlay();
      return cleanup;
    }

    fetch(activeUrl, { credentials: "include" })
      .then((res) => (res.ok ? res.blob() : null))
      .then((blob) => {
        if (cancelled || !blob || !mapRef.current) return;
        cleanup();
        const blobUrl = URL.createObjectURL(blob);
        createdBlobUrl = blobUrl;
        map.addSource("seg-overlay-source", {
          type: "image",
          url: blobUrl,
          coordinates: [
            [minLon, maxLat],
            [maxLon, maxLat],
            [maxLon, minLat],
            [minLon, minLat],
          ],
        });
        map.addLayer(
          {
            id: "seg-overlay-layer",
            type: "raster",
            source: "seg-overlay-source",
            paint: { "raster-opacity": segOpacityRef.current },
          },
          beforeLayer
        );
        addVectorOverlay();
      })
      .catch(() => {
        if (!cancelled) setTileError("Unable to load segmentation mask layer.");
      });

    return () => {
      cancelled = true;
      cleanup();
    };
  }, [
    segmentationResult,
    showSegmentation,
    mapReady,
  ]);

  useEffect(() => {
    const map = mapRef.current;
    if (map && mapReady && map.getLayer("seg-overlay-layer")) {
      map.setPaintProperty("seg-overlay-layer", "raster-opacity", segOpacity);
    }
  }, [segOpacity, mapReady]);

  const fitSelectedField = useCallback(() => {
    const map = mapRef.current;
    const field = fields.find((f) => f.id === selectedFieldId) || fields[0];
    if (!map || !field) return;
    const bbox = getBoundsArray(field.boundary);
    if (!bbox) return;
    map.fitBounds(
      [
        [bbox[0], bbox[1]],
        [bbox[2], bbox[3]],
      ],
      { padding: 70, maxZoom: 16.5, duration: 700 }
    );
  }, [fields, selectedFieldId]);

  useEffect(() => {
    if (mapReady && selectedFieldId) {
      fitSelectedField();
    }
  }, [selectedFieldId, mapReady, fitSelectedField]);

  const handleLocateMe = async () => {
    setLocating(true);
    setLocationError(null);
    await locateUser(mapRef.current, {
      onSuccess: (data) => {
        setDetectedLocation(data);
        if (mapRef.current) {
          userMarkerRef.current?.remove();
          userMarkerRef.current = new maplibregl.Marker({ color: "#06B6D4" })
            .setLngLat([data.longitude, data.latitude])
            .addTo(mapRef.current);
        }
        if (data.containing_fields.length > 0) {
          onSelectField(data.containing_fields[0].field_id);
        }
      },
      onError: (msg) => {
        setLocationError(msg);
      },
    });
    setLocating(false);
  };

  return (
    <div className={`relative w-full overflow-hidden rounded-xl border border-border bg-canopy-950 ${heightClass}`}>
      <div ref={containerRef} className="h-full w-full" />

      {tilesLoading && (
        <div className="pointer-events-none absolute right-14 top-3 z-10 flex items-center gap-1.5 rounded-lg border border-white/15 bg-canopy-950/85 px-2.5 py-1 text-[11px] text-emerald-100 shadow backdrop-blur">
          <Loader2 className="h-3 w-3 animate-spin" />
          <span>Loading tiles...</span>
        </div>
      )}

      {/* Top-Left Layer Controls */}
      <div className="absolute left-3 top-3 z-10 w-64 rounded-xl border border-white/15 bg-canopy-950/90 p-3.5 text-white shadow-xl backdrop-blur">
        <div className="mb-2.5 flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-emerald-200">
            <Layers className="h-3.5 w-3.5" />
            <span>Map Layers</span>
          </div>
          <div className="flex items-center gap-1">
            <Button
              size="sm"
              variant="ghost"
              disabled={locating}
              onClick={handleLocateMe}
              title="Detect current GPS location"
              className="h-6 px-2 text-[11px] text-cyan-200 hover:bg-white/10 hover:text-white"
            >
              <LocateFixed className="mr-1 h-3 w-3" /> {locating ? "..." : "GPS"}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={fitSelectedField}
              className="h-6 px-2 text-[11px] text-emerald-200 hover:bg-white/10 hover:text-white"
            >
              <Maximize2 className="mr-1 h-3 w-3" /> Fit AOI
            </Button>
          </div>
        </div>

        {/* Basemap Selector */}
        <div className="mb-3 grid grid-cols-3 gap-1 rounded-lg bg-white/10 p-1 text-[11px]">
          {(Object.keys(BASEMAP_TILES) as BasemapId[]).map((key) => (
            <button
              key={key}
              onClick={() => setBasemap(key)}
              className={`rounded-md py-1 font-medium transition ${
                basemap === key ? "bg-canopy-600 text-white" : "text-emerald-100/70 hover:text-white"
              }`}
            >
              {key === "satellite" ? "Sat" : key === "osm" ? "OSM" : "Light"}
            </button>
          ))}
        </div>

        <div className="space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <span>Field Boundaries</span>
            <Switch checked={showBoundaries} onCheckedChange={setShowBoundaries} />
          </div>

          {satelliteImage && (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <span>Satellite Composite</span>
                <Switch checked={showComposite} onCheckedChange={setShowComposite} />
              </div>
              {showComposite && (
                <div className="space-y-2 rounded-lg bg-white/5 p-2">
                  <div className="grid grid-cols-2 gap-1 text-[10px]">
                    <button
                      type="button"
                      onClick={() => setCompositeMode("true_color")}
                      className={`rounded py-1 font-medium ${
                        compositeMode === "true_color" ? "bg-canopy-600 text-white" : "text-emerald-100/70"
                      }`}
                    >
                      True Color
                    </button>
                    <button
                      type="button"
                      onClick={() => setCompositeMode("false_color")}
                      className={`rounded py-1 font-medium ${
                        compositeMode === "false_color" ? "bg-canopy-600 text-white" : "text-emerald-100/70"
                      }`}
                    >
                      False Color (NIR)
                    </button>
                  </div>
                  <Slider
                    value={[Math.round(compositeOpacity * 100)]}
                    min={10}
                    max={100}
                    step={5}
                    onValueChange={(v) => setCompositeOpacity((v[0] ?? 85) / 100)}
                  />
                </div>
              )}
            </div>
          )}

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span>NDVI Heatmap</span>
              <Switch checked={showNdvi} onCheckedChange={setShowNdvi} />
            </div>
            {showNdvi && (
              <Slider
                value={[Math.round(ndviOpacity * 100)]}
                min={10}
                max={100}
                step={5}
                onValueChange={(v) => setNdviOpacity((v[0] ?? 75) / 100)}
              />
            )}
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span>U-Net Stress Mask</span>
              <Switch checked={showSegmentation} onCheckedChange={setShowSegmentation} />
            </div>
            {showSegmentation && (
              <Slider
                value={[Math.round(segOpacity * 100)]}
                min={10}
                max={100}
                step={5}
                onValueChange={(v) => setSegOpacity((v[0] ?? 80) / 100)}
              />
            )}
          </div>
        </div>
      </div>

      {/* Bottom-Left Scientific Legend */}
      <div className="absolute bottom-3 left-3 z-10 rounded-xl border border-white/15 bg-canopy-950/90 px-3.5 py-2.5 text-[11px] text-white shadow-lg backdrop-blur">
        <div className="mb-1.5 flex items-center gap-2 font-semibold text-emerald-200">
          <span>Spectral &amp; Segmentation Legend</span>
          {segmentationResult?.inference_mode === "demo_exploratory" && (
            <Badge variant="warning" className="text-[10px]">
              Exploratory Mode
            </Badge>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-emerald-600" /> Healthy (&ge; 0.50)
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-amber-400" /> Moderate (0.25–0.50)
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-red-600" /> Severe (&lt; 0.25)
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm border border-orange-300 bg-orange-600" /> Segmented Stress Zone
          </span>
        </div>
        {inspectedPoint && (
          <p className="mt-1.5 border-t border-white/10 pt-1.5 font-mono text-[10px] text-emerald-100/85">
            Inspected: {inspectedPoint.lat}°, {inspectedPoint.lon}° •{" "}
            {inspectedPoint.inStressZone ? "Candidate Stress Zone" : "Healthy / Outside Stress Polygon"}
          </p>
        )}
        {detectedLocation && (
          <p className="mt-1.5 border-t border-white/10 pt-1.5 font-mono text-[10px] text-cyan-200">
            GPS: {detectedLocation.latitude.toFixed(5)}°, {detectedLocation.longitude.toFixed(5)}°
            {detectedLocation.accuracy_m != null ? ` (±${Math.round(detectedLocation.accuracy_m)}m)` : ""}
            {detectedLocation.reverse_geocode?.locality ? ` • ${detectedLocation.reverse_geocode.locality}` : ""}
            {detectedLocation.nearest_field
              ? ` • ${
                  detectedLocation.nearest_field.inside_boundary
                    ? `Inside ${detectedLocation.nearest_field.field_name}`
                    : `${Math.round(detectedLocation.nearest_field.distance_m)}m from ${detectedLocation.nearest_field.field_name}`
                }`
              : ""}
          </p>
        )}
        {locationError && (
          <p className="mt-1.5 border-t border-white/10 pt-1.5 text-[10px] text-amber-300">{locationError}</p>
        )}
        {ndviResult && !ndviResult.is_available && showNdvi && (
          <p className="mt-1.5 border-t border-white/10 pt-1.5 text-[10px] text-amber-200">
            NDVI overlay unavailable: {ndviResult.unavailable_reason || "missing NIR band"} (base map remains active)
          </p>
        )}
        {tileError && (
          <p className="mt-1.5 border-t border-white/10 pt-1.5 text-[10px] text-amber-300">{tileError}</p>
        )}
      </div>
    </div>
  );
}
