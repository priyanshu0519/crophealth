"use client";

import React, { useEffect, useMemo, useState } from "react";
import { AlertTriangle, BrainCircuit, CheckCircle2, Download, ShieldAlert } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { AuthenticatedImage } from "@/components/maps/AuthenticatedImage";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest, ApiError, authenticatedDownload } from "@/lib/api";
import { formatArea } from "@/lib/utils";
import type { ModelInfo, SegmentationResult } from "@/types/api";

export default function SegmentationPage() {
  const [results, setResults] = useState<SegmentationResult[]>([]);
  const [modelInfo, setModelInfo] = useState<ModelInfo | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      apiRequest<SegmentationResult[]>("/segmentation"),
      apiRequest<ModelInfo>("/segmentation/model-info").catch(() => null),
    ])
      .then(([items, info]) => {
        setResults(items);
        setModelInfo(info);
        if (items.length > 0) setSelectedId(items[0].id);
      })
      .finally(() => setLoading(false));
  }, []);

  const selected = useMemo(
    () => results.find((r) => r.id === selectedId) || results[0] || null,
    [results, selectedId]
  );

  return (
    <AppShell
      title="AI-Based Disease Region Segmentation"
      subtitle="PyTorch U-Net crop stress segmentation pipeline with modular preprocessing, postprocessing, and export"
    >
      {loading ? (
        <div className="h-96 animate-pulse rounded-xl bg-white" />
      ) : !selected ? (
        <Card>
          <CardContent className="p-8 text-center text-sm text-muted-foreground">
            No segmentation results available yet. Submit a processing job on an uploaded GeoTIFF.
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
                  {r.field_name} — {r.acquisition_date || r.created_at.slice(0, 10)} ({r.affected_pct.toFixed(1)}%
                  affected)
                </option>
              ))}
            </select>

            <div className="flex flex-wrap items-center gap-2">
              {downloadError && <span className="text-xs text-red-700">{downloadError}</span>}
              <Button
                variant="outline"
                size="sm"
                onClick={async () => {
                  setDownloadError(null);
                  try {
                    await authenticatedDownload(
                      `/api/segmentation/${selected.id}/mask`,
                      `field_${selected.field_id.slice(0, 8)}_seg_mask.tif`
                    );
                  } catch (err) {
                    setDownloadError(err instanceof ApiError ? err.detail : "Failed to download mask.");
                  }
                }}
              >
                <Download className="h-4 w-4" /> Export Mask GeoTIFF
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={async () => {
                  setDownloadError(null);
                  try {
                    await authenticatedDownload(
                      `/api/segmentation/${selected.id}/geojson`,
                      `field_${selected.field_id.slice(0, 8)}_affected_zones.geojson`
                    );
                  } catch (err) {
                    setDownloadError(err instanceof ApiError ? err.detail : "Failed to download GeoJSON.");
                  }
                }}
              >
                <Download className="h-4 w-4" /> Export Affected GeoJSON
              </Button>
            </div>
          </div>

          {/* Transparent Mode Disclaimer Banner */}
          <div
            className={`flex items-start gap-3 rounded-xl border p-4 text-xs ${
              selected.inference_mode === "trained_weights"
                ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                : "border-amber-300 bg-amber-50 text-amber-950"
            }`}
          >
            {selected.inference_mode === "trained_weights" ? (
              <BrainCircuit className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" />
            ) : (
              <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" />
            )}
            <div className="space-y-1">
              <div className="flex items-center gap-2 font-semibold">
                <span>Model: {selected.model_name}</span>
                <Badge variant={selected.inference_mode === "trained_weights" ? "success" : "warning"}>
                  {selected.inference_mode === "trained_weights" ? "Trained U-Net Weights" : "Demonstration / Exploratory Mode"}
                </Badge>
              </div>
              <p>{selected.disclaimer}</p>
            </div>
          </div>

          {/* Summary KPIs */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Predicted Healthy Area</CardDescription>
                <CardTitle className="font-mono text-2xl text-emerald-700">
                  {formatArea(selected.healthy_area_ha)}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">Excludes NoData pixels</CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Candidate Affected Area</CardDescription>
                <CardTitle className="font-mono text-2xl text-orange-700">
                  {formatArea(selected.affected_area_ha)}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {selected.affected_pct.toFixed(2)}% of valid canopy area
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Mean Pixel Confidence</CardDescription>
                <CardTitle className="font-mono text-2xl">
                  {selected.mean_confidence !== null ? `${(selected.mean_confidence * 100).toFixed(1)}%` : "—"}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">Model version {selected.model_version}</CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Postprocessing Filter</CardDescription>
                <CardTitle className="font-mono text-2xl">
                  &ge;{selected.class_breakdown_json?.min_component_pixels ?? 16} px
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">Connected-component noise removal</CardContent>
            </Card>
          </div>

          {/* Visual Mask & Breakdown */}
          <div className="grid gap-6 lg:grid-cols-12">
            <Card className="lg:col-span-6">
              <CardHeader>
                <CardTitle className="text-sm">Segmentation Mask Overlay</CardTitle>
                <CardDescription>Orange regions = candidate stressed/affected crop patches; Green = healthy</CardDescription>
              </CardHeader>
              <CardContent>
                <AuthenticatedImage
                  srcPath={selected.overlay_url}
                  alt="Segmentation overlay"
                  className="h-72 w-full rounded-lg border border-border bg-canopy-950 object-contain"
                />
              </CardContent>
            </Card>

            <Card className="lg:col-span-6">
              <CardHeader>
                <CardTitle className="text-sm">Pipeline Diagnostics &amp; Pixel Counts</CardTitle>
                <CardDescription>Reproducible pixel accounting and clinical caution</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4 text-xs">
                <div className="grid grid-cols-2 gap-3 rounded-lg border border-border bg-earth-50 p-4">
                  <div>
                    <p className="text-muted-foreground">Healthy Crop Pixels</p>
                    <p className="mt-1 font-mono text-sm font-semibold">
                      {selected.class_breakdown_json?.healthy_pixels ?? 0}
                    </p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Candidate Affected Pixels</p>
                    <p className="mt-1 font-mono text-sm font-semibold text-orange-700">
                      {selected.class_breakdown_json?.potentially_affected_pixels ?? 0}
                    </p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Excluded NoData Pixels</p>
                    <p className="mt-1 font-mono text-sm font-semibold">
                      {selected.class_breakdown_json?.excluded_nodata_pixels ?? 0}
                    </p>
                  </div>
                  <div>
                    <p className="text-muted-foreground">Vector Stress Polygons</p>
                    <p className="mt-1 font-mono text-sm font-semibold">
                      {selected.affected_regions_geojson ? "Generated (GeoJSON)" : "None"}
                    </p>
                  </div>
                </div>

                <div className="flex items-start gap-2 rounded-lg border border-border p-3 text-muted-foreground">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  <span>
                    Satellite segmentation identifies spatial anomalies correlated with chlorophyll or moisture stress.
                    Confirm pest, fungal, or nutrient causes via ground scouting before treatment.
                  </span>
                </div>
              </CardContent>
            </Card>
          </div>

          {modelInfo && (
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle className="text-sm">Model Card, Held-Out Evaluation &amp; Scope Limitations</CardTitle>
                    <CardDescription>{modelInfo.architecture}</CardDescription>
                  </div>
                  <Badge variant={modelInfo.weights_loaded ? "success" : "warning"}>
                    {modelInfo.weights_loaded ? "Trained Checkpoint Loaded" : "Exploratory Baseline Active"}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="grid gap-6 text-xs lg:grid-cols-12">
                <div className="space-y-3 lg:col-span-6">
                  <div className="grid grid-cols-2 gap-2 rounded-lg border border-border bg-earth-50 p-3">
                    <span className="text-muted-foreground">Runtime Engine:</span>
                    <span className="font-mono font-medium">{modelInfo.framework}</span>
                    <span className="text-muted-foreground">Patch / Tile Size:</span>
                    <span className="font-mono font-medium">{modelInfo.tile_size_px} × {modelInfo.tile_size_px} px</span>
                    <span className="text-muted-foreground">Input Channels:</span>
                    <span className="font-mono font-medium">{modelInfo.input_channels.join(", ")}</span>
                    <span className="text-muted-foreground">Checkpoint File:</span>
                    <span className="font-mono font-medium">{modelInfo.weights_filename}</span>
                  </div>
                  <p className="text-muted-foreground">
                    <strong>Postprocessing:</strong> {modelInfo.postprocessing}
                  </p>
                  <div className="space-y-1.5">
                    <p className="font-semibold text-canopy-950">Documented Scope &amp; Limitations</p>
                    <ul className="space-y-1 text-muted-foreground">
                      {modelInfo.limitations.map((lim) => (
                        <li key={lim} className="flex items-start gap-2">
                          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-canopy-700" />
                          <span>{lim}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="space-y-3 lg:col-span-6">
                  <p className="font-semibold text-canopy-950">Held-Out Spatial Test Evaluation</p>
                  <p className="rounded-lg border border-border bg-earth-50 p-3 text-muted-foreground">
                    {modelInfo.evaluation_note}
                  </p>
                  {modelInfo.evaluation_available && modelInfo.evaluation_metrics?.test_metrics ? (
                    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                      <div className="rounded-lg border border-border p-2.5">
                        <p className="text-muted-foreground">IoU (Jaccard)</p>
                        <p className="mt-1 font-mono text-base font-bold text-canopy-950">
                          {modelInfo.evaluation_metrics.test_metrics.iou.toFixed(3)}
                        </p>
                      </div>
                      <div className="rounded-lg border border-border p-2.5">
                        <p className="text-muted-foreground">Dice / F1</p>
                        <p className="mt-1 font-mono text-base font-bold text-canopy-950">
                          {modelInfo.evaluation_metrics.test_metrics.dice.toFixed(3)}
                        </p>
                      </div>
                      <div className="rounded-lg border border-border p-2.5">
                        <p className="text-muted-foreground">Precision</p>
                        <p className="mt-1 font-mono text-base font-bold text-canopy-950">
                          {modelInfo.evaluation_metrics.test_metrics.precision.toFixed(3)}
                        </p>
                      </div>
                      <div className="rounded-lg border border-border p-2.5">
                        <p className="text-muted-foreground">Recall</p>
                        <p className="mt-1 font-mono text-base font-bold text-canopy-950">
                          {modelInfo.evaluation_metrics.test_metrics.recall.toFixed(3)}
                        </p>
                      </div>
                    </div>
                  ) : (
                    <div className="rounded-lg border border-dashed border-border p-4 text-center text-muted-foreground">
                      Run <span className="font-mono">python ml_models/training/train_unet.py --manifest ...</span> with
                      field-verified labels to record held-out IoU, Dice, Precision, Recall, and confusion matrix metrics.
                    </div>
                  )}
                </div>
              </CardContent>
            </Card>
          )}
        </div>
      )}
    </AppShell>
  );
}
