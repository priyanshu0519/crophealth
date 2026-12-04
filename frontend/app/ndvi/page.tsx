"use client";

import React, { useEffect, useMemo, useState } from "react";
import { AlertCircle, Download, Info } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { NDVIHistogramChart, NDVITrendChart } from "@/components/charts/AnalyticsCharts";
import { AuthenticatedImage } from "@/components/maps/AuthenticatedImage";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest, ApiError, authenticatedDownload } from "@/lib/api";
import { formatArea, formatNdvi } from "@/lib/utils";
import type { NDVIResult } from "@/types/api";

export default function NDVIPage() {
  const [results, setResults] = useState<NDVIResult[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiRequest<NDVIResult[]>("/ndvi")
      .then((items) => {
        setResults(items);
        if (items.length > 0) setSelectedId(items[0].id);
      })
      .finally(() => setLoading(false));
  }, []);

  const selected = useMemo(
    () => results.find((r) => r.id === selectedId) || results[0] || null,
    [results, selectedId]
  );

  const comparisonSeries = useMemo(() => {
    if (!selected) return [];
    return results
      .filter((r) => r.field_id === selected.field_id && r.is_available)
      .slice()
      .sort((a, b) => (a.acquisition_date || "").localeCompare(b.acquisition_date || ""))
      .map((r) => ({
        date: r.acquisition_date || r.created_at.slice(0, 10),
        field_name: r.field_name || r.field_id,
        mean_ndvi: r.mean_ndvi,
        healthy_area_ha: r.healthy_area_ha,
        stressed_area_ha: r.moderate_stress_area_ha + r.severe_stress_area_ha,
      }));
  }, [results, selected]);

  return (
    <AppShell
      title="NDVI Spectral Vegetation Analysis"
      subtitle="Band-validated calculation of NDVI = (NIR - Red) / (NIR + Red) with NoData and zero-denominator masking"
    >
      {loading ? (
        <div className="h-96 animate-pulse rounded-xl bg-white" />
      ) : !selected ? (
        <Card>
          <CardContent className="p-8 text-center text-sm text-muted-foreground">
            No NDVI analysis records found. Upload a 4-band GeoTIFF to compute NDVI.
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <select
              className="w-full max-w-md rounded-lg border border-input bg-white px-3 py-2 text-sm"
              value={selected.id}
              onChange={(e) => setSelectedId(e.target.value)}
            >
              {results.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.field_name} — {r.acquisition_date || r.created_at.slice(0, 10)}{" "}
                  {r.is_available ? `(NDVI ${formatNdvi(r.mean_ndvi)})` : "(Unavailable)"}
                </option>
              ))}
            </select>

            {selected.is_available && (
              <div className="flex items-center gap-2">
                {downloadError && <span className="text-xs text-red-700">{downloadError}</span>}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={async () => {
                    setDownloadError(null);
                    try {
                      await authenticatedDownload(
                        `/api/ndvi/${selected.id}/download`,
                        `field_${selected.field_id.slice(0, 8)}_ndvi.tif`
                      );
                    } catch (err) {
                      setDownloadError(err instanceof ApiError ? err.detail : "Download failed.");
                    }
                  }}
                >
                  <Download className="h-4 w-4" /> Download NDVI GeoTIFF
                </Button>
              </div>
            )}
          </div>

          {!selected.is_available ? (
            <Card className="border-amber-200 bg-amber-50">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base text-amber-900">
                  <AlertCircle className="h-5 w-5" />
                  NDVI Unavailable for This Observation
                </CardTitle>
              </CardHeader>
              <CardContent className="text-sm text-amber-900">
                <p>{selected.unavailable_reason}</p>
              </CardContent>
            </Card>
          ) : (
            <>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Mean NDVI (Min / Max)</CardDescription>
                    <CardTitle className="font-mono text-2xl">{formatNdvi(selected.mean_ndvi)}</CardTitle>
                  </CardHeader>
                  <CardContent className="font-mono text-xs text-muted-foreground">
                    {formatNdvi(selected.min_ndvi)} to {formatNdvi(selected.max_ndvi)} (σ {formatNdvi(selected.std_ndvi)})
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Healthy Canopy (&ge; 0.50)</CardDescription>
                    <CardTitle className="font-mono text-2xl text-emerald-700">
                      {formatArea(selected.healthy_area_ha)}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    Valid pixels: {selected.valid_pixel_pct.toFixed(1)}%
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Moderate Stress (0.25–0.50)</CardDescription>
                    <CardTitle className="font-mono text-2xl text-amber-600">
                      {formatArea(selected.moderate_stress_area_ha)}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">Exploratory threshold band</CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Severe Stress (&lt; 0.25)</CardDescription>
                    <CardTitle className="font-mono text-2xl text-red-700">
                      {formatArea(selected.severe_stress_area_ha)}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">Priority scouting target</CardContent>
                </Card>
              </div>

              <div className="grid gap-6 lg:grid-cols-12">
                <Card className="lg:col-span-5">
                  <CardHeader>
                    <div className="flex items-center justify-between">
                      <CardTitle className="text-sm">Color-Coded NDVI Raster</CardTitle>
                      {selected.is_demo && <Badge variant="secondary">Demo</Badge>}
                    </div>
                    <CardDescription>Red/Amber = low vigor/bare soil, Emerald = dense canopy</CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    <AuthenticatedImage
                      srcPath={selected.overlay_url}
                      alt="NDVI raster overlay"
                      className="h-64 w-full rounded-lg border border-border bg-canopy-950 object-contain"
                    />
                    <div className="flex items-start gap-2 rounded-lg bg-earth-100 p-3 text-xs text-earth-700">
                      <Info className="mt-0.5 h-4 w-4 shrink-0" />
                      <span>{selected.disclaimer}</span>
                    </div>
                  </CardContent>
                </Card>

                <Card className="lg:col-span-7">
                  <CardHeader>
                    <CardTitle className="text-sm">NDVI Pixel Distribution Histogram</CardTitle>
                    <CardDescription>Percentage of valid crop pixels across 10 NDVI intervals</CardDescription>
                  </CardHeader>
                  <CardContent>
                    <NDVIHistogramChart bins={selected.histogram_json} />
                  </CardContent>
                </Card>
              </div>

              {comparisonSeries.length > 1 && (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-sm">Multi-Date NDVI Comparison — {selected.field_name}</CardTitle>
                    <CardDescription>Temporal progression across {comparisonSeries.length} observation dates</CardDescription>
                  </CardHeader>
                  <CardContent>
                    <NDVITrendChart data={comparisonSeries} />
                  </CardContent>
                </Card>
              )}
            </>
          )}
        </div>
      )}
    </AppShell>
  );
}
