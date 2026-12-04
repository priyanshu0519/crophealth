"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Download, Info, MapPin } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { GeospatialMap } from "@/components/maps/GeospatialMap";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest, ApiError, authenticatedDownload } from "@/lib/api";
import { formatArea, formatNdvi } from "@/lib/utils";
import type { AgriculturalField, NDVIResult, SatelliteImage, SegmentationResult } from "@/types/api";

export default function MapWorkspacePage() {
  const [fields, setFields] = useState<AgriculturalField[]>([]);
  const [images, setImages] = useState<SatelliteImage[]>([]);
  const [ndviList, setNdviList] = useState<NDVIResult[]>([]);
  const [segList, setSegList] = useState<SegmentationResult[]>([]);
  const [selectedFieldId, setSelectedFieldId] = useState<string | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      apiRequest<AgriculturalField[]>("/fields"),
      apiRequest<SatelliteImage[]>("/satellite-images"),
      apiRequest<NDVIResult[]>("/ndvi"),
      apiRequest<SegmentationResult[]>("/segmentation"),
    ])
      .then(([f, imgs, n, s]) => {
        setFields(f);
        setImages(imgs);
        setNdviList(n);
        setSegList(s);
        if (f.length > 0) setSelectedFieldId(f[0].id);
      })
      .finally(() => setLoading(false));
  }, []);

  const selectedField = useMemo(
    () => fields.find((f) => f.id === selectedFieldId) || null,
    [fields, selectedFieldId]
  );

  const fieldNdviRuns = useMemo(
    () => ndviList.filter((n) => n.field_id === selectedFieldId),
    [ndviList, selectedFieldId]
  );

  useEffect(() => {
    if (fieldNdviRuns.length > 0) {
      setSelectedJobId(fieldNdviRuns[0].job_id);
    } else {
      setSelectedJobId(null);
    }
  }, [selectedFieldId, fieldNdviRuns.length]);

  const activeNdvi = useMemo(
    () => fieldNdviRuns.find((n) => n.job_id === selectedJobId) || fieldNdviRuns[0] || null,
    [fieldNdviRuns, selectedJobId]
  );

  const activeSeg = useMemo(
    () =>
      segList.find((s) => s.field_id === selectedFieldId && (!selectedJobId || s.job_id === selectedJobId)) ||
      segList.find((s) => s.field_id === selectedFieldId) ||
      null,
    [segList, selectedFieldId, selectedJobId]
  );

  const activeSatImage = useMemo(() => {
    const targetSatId = activeNdvi?.satellite_image_id || activeSeg?.satellite_image_id;
    if (targetSatId) {
      return images.find((img) => img.id === targetSatId) || null;
    }
    return images.find((img) => img.field_id === selectedFieldId) || null;
  }, [images, activeNdvi?.satellite_image_id, activeSeg?.satellite_image_id, selectedFieldId]);

  const handleDownload = async (path: string, filename: string) => {
    setDownloadError(null);
    try {
      await authenticatedDownload(path, filename);
    } catch (err) {
      setDownloadError(err instanceof ApiError ? err.detail : "Download failed.");
    }
  };

  return (
    <AppShell
      title="Interactive Geospatial Workspace"
      subtitle="MapLibre GL spatial inspector for field boundaries, NDVI overlays, and U-Net candidate stress zones"
    >
      {loading ? (
        <div className="h-[620px] animate-pulse rounded-xl bg-white" />
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Full-width primary map canvas */}
          <div className="lg:col-span-8 xl:col-span-9">
            <GeospatialMap
              fields={fields}
              selectedFieldId={selectedFieldId}
              onSelectField={(fid) => setSelectedFieldId(fid)}
              satelliteImage={activeSatImage}
              ndviResult={activeNdvi}
              segmentationResult={activeSeg}
              heightClass="h-[640px]"
            />
          </div>

          {/* Right Inspector Panel */}
          <div className="space-y-4 lg:col-span-4 xl:col-span-3">
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-sm">
                  <MapPin className="h-4 w-4 text-canopy-700" />
                  Region &amp; Date Selector
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div>
                  <label className="mb-1 block font-medium text-muted-foreground">Agricultural Field</label>
                  <select
                    className="w-full rounded-lg border border-input bg-white px-3 py-2 text-xs"
                    value={selectedFieldId || ""}
                    onChange={(e) => setSelectedFieldId(e.target.value)}
                  >
                    {fields.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.name} ({f.crop_type})
                      </option>
                    ))}
                  </select>
                </div>

                {fieldNdviRuns.length > 0 && (
                  <div>
                    <label className="mb-1 block font-medium text-muted-foreground">Observation Date</label>
                    <select
                      className="w-full rounded-lg border border-input bg-white px-3 py-2 text-xs"
                      value={selectedJobId || ""}
                      onChange={(e) => setSelectedJobId(e.target.value)}
                    >
                      {fieldNdviRuns.map((run) => (
                        <option key={run.job_id} value={run.job_id}>
                          {run.acquisition_date || run.created_at.slice(0, 10)} — NDVI {formatNdvi(run.mean_ndvi)}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </CardContent>
            </Card>

            {selectedField && (
              <Card>
                <CardHeader className="pb-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <CardTitle className="text-sm">{selectedField.name}</CardTitle>
                      <CardDescription className="text-xs">
                        {selectedField.farm_name} • {selectedField.crop_type}
                      </CardDescription>
                    </div>
                    {selectedField.is_demo && <Badge variant="secondary">Demo</Badge>}
                  </div>
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  <div className="grid grid-cols-2 gap-2 rounded-lg bg-canopy-50 p-3">
                    <div>
                      <p className="text-muted-foreground">Geodesic Area</p>
                      <p className="font-mono font-semibold text-canopy-950">{formatArea(selectedField.area_ha)}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">CRS</p>
                      <p className="font-mono font-semibold text-canopy-950">EPSG:{selectedField.crs_epsg}</p>
                    </div>
                  </div>

                  {activeSatImage && (
                    <div className="space-y-1 rounded-lg border border-border bg-earth-50 p-2.5 text-[11px]">
                      <p className="font-semibold text-canopy-950">Satellite Source Metadata</p>
                      <p className="text-muted-foreground">
                        {activeSatImage.source_sensor} • {activeSatImage.acquisition_date}
                      </p>
                      <p className="font-mono text-muted-foreground">
                        {activeSatImage.width_px}×{activeSatImage.height_px} px • {activeSatImage.band_count} bands
                        {activeSatImage.cloud_cover_pct !== null ? ` • ${activeSatImage.cloud_cover_pct}% cloud` : ""}
                      </p>
                    </div>
                  )}

                  {activeNdvi && (
                    <div className="space-y-1.5 rounded-lg border border-border p-3">
                      <p className="font-semibold text-canopy-950">NDVI Indicators</p>
                      {activeNdvi.is_available ? (
                        <div className="grid grid-cols-2 gap-y-1">
                          <span className="text-muted-foreground">Mean / Max:</span>
                          <span className="font-mono font-medium">
                            {formatNdvi(activeNdvi.mean_ndvi)} / {formatNdvi(activeNdvi.max_ndvi)}
                          </span>
                          <span className="text-muted-foreground">Healthy:</span>
                          <span className="font-mono text-emerald-700">{formatArea(activeNdvi.healthy_area_ha)}</span>
                          <span className="text-muted-foreground">Moderate / Severe:</span>
                          <span className="font-mono text-orange-700">
                            {formatArea(activeNdvi.moderate_stress_area_ha + activeNdvi.severe_stress_area_ha)}
                          </span>
                        </div>
                      ) : (
                        <p className="text-amber-700">{activeNdvi.unavailable_reason}</p>
                      )}
                    </div>
                  )}

                  {activeSeg && (
                    <div className="space-y-1.5 rounded-lg border border-border p-3">
                      <div className="flex items-center justify-between">
                        <p className="font-semibold text-canopy-950">U-Net Stress Mask</p>
                        <Badge variant={activeSeg.inference_mode === "trained_weights" ? "success" : "warning"}>
                          {activeSeg.inference_mode === "trained_weights" ? "Trained" : "Exploratory"}
                        </Badge>
                      </div>
                      <div className="grid grid-cols-2 gap-y-1">
                        <span className="text-muted-foreground">Candidate Affected:</span>
                        <span className="font-mono font-semibold text-orange-700">
                          {formatArea(activeSeg.affected_area_ha)} ({activeSeg.affected_pct.toFixed(1)}%)
                        </span>
                        <span className="text-muted-foreground">Healthy Area:</span>
                        <span className="font-mono text-emerald-700">{formatArea(activeSeg.healthy_area_ha)}</span>
                      </div>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 text-[11px]"
                          onClick={() =>
                            handleDownload(
                              `/api/segmentation/${activeSeg.id}/geojson`,
                              `affected_zones_${activeSeg.field_id.slice(0, 8)}.geojson`
                            )
                          }
                        >
                          <Download className="h-3 w-3" /> GeoJSON
                        </Button>
                        {activeNdvi?.is_available && (
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 text-[11px]"
                            onClick={() =>
                              handleDownload(
                                `/api/ndvi/${activeNdvi.id}/download`,
                                `ndvi_${activeNdvi.field_id.slice(0, 8)}.tif`
                              )
                            }
                          >
                            <Download className="h-3 w-3" /> NDVI TIF
                          </Button>
                        )}
                      </div>
                      {downloadError && <p className="mt-1 text-[11px] text-red-700">{downloadError}</p>}
                    </div>
                  )}

                  <div className="flex items-start gap-2 rounded-lg bg-earth-100 p-2.5 text-[11px] text-earth-700">
                    <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>
                      Highlighted stress zones indicate spectral/segmentation anomalies for scouting and are not
                      laboratory disease diagnoses.
                    </span>
                  </div>

                  <Button variant="outline" size="sm" className="w-full" asChild>
                    <Link href="/upload">Upload New Observation for Field</Link>
                  </Button>
                </CardContent>
              </Card>
            )}
          </div>
        </div>
      )}
    </AppShell>
  );
}
