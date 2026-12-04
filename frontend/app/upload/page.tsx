"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Cloud, FileCode2, Play, Satellite, Search, UploadCloud } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { AuthenticatedImage } from "@/components/maps/AuthenticatedImage";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { apiRequest, ApiError, getCsrfCookie, uploadSatelliteWithProgress } from "@/lib/api";
import { formatBytes } from "@/lib/utils";
import type {
  AgriculturalField,
  ProcessingJob,
  SatelliteImage,
  STACAcquireResponse,
  STACSceneItem,
  STACSearchResponse,
} from "@/types/api";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") || "http://localhost:8000/api";

export default function UploadPage() {
  const [fields, setFields] = useState<AgriculturalField[]>([]);
  const [images, setImages] = useState<SatelliteImage[]>([]);
  const [selectedFieldId, setSelectedFieldId] = useState("");

  // Path A: Automatic Sentinel-2 STAC Discovery
  const [stacStart, setStacStart] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() - 45);
    return d.toISOString().slice(0, 10);
  });
  const [stacEnd, setStacEnd] = useState(() => new Date().toISOString().slice(0, 10));
  const [maxCloud, setMaxCloud] = useState("25");
  const [searchingStac, setSearchingStac] = useState(false);
  const [stacProvider, setStacProvider] = useState<string | null>(null);
  const [stacScenes, setStacScenes] = useState<STACSceneItem[]>([]);
  const [acquiringId, setAcquiringId] = useState<string | null>(null);

  // Path B1: Single Multiband GeoTIFF
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [acqDate, setAcqDate] = useState(new Date().toISOString().slice(0, 10));
  const [sensor, setSensor] = useState("Sentinel-2 L2A");
  const [cloudCover, setCloudCover] = useState("5");
  const [bandPreset, setBandPreset] = useState<"auto" | "s2_4band" | "cir_3band" | "two_band" | "rgb_only">("auto");
  const [redBand, setRedBand] = useState("");
  const [nirBand, setNirBand] = useState("");
  const [stressThreshold, setStressThreshold] = useState("0.35");

  // Per-observation job band override initialized strictly from uploadedImage.band_mapping_json
  const [jobRedBand, setJobRedBand] = useState("");
  const [jobNirBand, setJobNirBand] = useState("");

  // Path B2: Separate Red & NIR GeoTIFFs
  const [redFile, setRedFile] = useState<File | null>(null);
  const [nirFile, setNirFile] = useState<File | null>(null);
  const [greenFile, setGreenFile] = useState<File | null>(null);
  const [blueFile, setBlueFile] = useState<File | null>(null);
  const [sclFile, setSclFile] = useState<File | null>(null);

  const [uploadPct, setUploadPct] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [uploadedImage, setUploadedImage] = useState<SatelliteImage | null>(null);
  const [previewComposite, setPreviewComposite] = useState<"true_color" | "false_color">("false_color");
  const [activeJob, setActiveJob] = useState<ProcessingJob | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    const [f, imgs] = await Promise.all([
      apiRequest<AgriculturalField[]>("/fields"),
      apiRequest<SatelliteImage[]>("/satellite-images"),
    ]);
    setFields(f);
    setImages(imgs);
    setSelectedFieldId((prev) => prev || (f.length > 0 ? f[0].id : ""));
  }, []);

  useEffect(() => {
    loadWorkspace().catch(() => {});
  }, [loadWorkspace]);

  useEffect(() => {
    if (!uploadedImage) {
      setJobRedBand("");
      setJobNirBand("");
      return;
    }
    const r = uploadedImage.band_mapping_json?.red;
    const n = uploadedImage.band_mapping_json?.nir;
    setJobRedBand(r != null ? String(r) : "");
    setJobNirBand(n != null ? String(n) : "");
  }, [uploadedImage]);

  const applyBandPreset = (preset: "auto" | "s2_4band" | "cir_3band" | "two_band" | "rgb_only") => {
    setBandPreset(preset);
    if (preset === "auto" || preset === "rgb_only") {
      setRedBand("");
      setNirBand("");
    } else if (preset === "s2_4band") {
      setRedBand("3");
      setNirBand("4");
    } else if (preset === "cir_3band") {
      setRedBand("1");
      setNirBand("3");
    } else if (preset === "two_band") {
      setRedBand("1");
      setNirBand("2");
    }
  };

  useEffect(() => {
    if (!activeJob || activeJob.status === "completed" || activeJob.status === "failed") return;
    const timer = setInterval(async () => {
      try {
        const updated = await apiRequest<ProcessingJob>(`/processing-jobs/${activeJob.id}`);
        setActiveJob(updated);
        if (updated.status === "completed" || updated.status === "failed") {
          clearInterval(timer);
        }
      } catch {
        clearInterval(timer);
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [activeJob]);

  const handleStacSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFieldId) {
      setError("Create or select an agricultural field first.");
      return;
    }
    setError(null);
    setSearchingStac(true);
    setStacScenes([]);
    try {
      const res = await apiRequest<STACSearchResponse>("/satellite-images/stac/search", {
        method: "POST",
        body: JSON.stringify({
          field_id: selectedFieldId,
          start_date: stacStart,
          end_date: stacEnd,
          max_cloud_cover: Number(maxCloud) || 30,
        }),
      });
      setStacProvider(res.provider);
      setStacScenes(res.scenes);
      if (res.scenes.length === 0) {
        setError("No Sentinel-2 L2A scenes found matching that AOI, date range, and cloud cover.");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "STAC discovery failed.");
    } finally {
      setSearchingStac(false);
    }
  };

  const handleStacAcquire = async (scene: STACSceneItem) => {
    if (!selectedFieldId) return;
    setError(null);
    setAcquiringId(scene.stac_item_id);
    setUploadedImage(null);
    setActiveJob(null);
    try {
      const res = await apiRequest<STACAcquireResponse>("/satellite-images/stac/acquire", {
        method: "POST",
        body: JSON.stringify({
          field_id: selectedFieldId,
          stac_item_id: scene.stac_item_id,
          collection: scene.collection,
          provider: scene.provider,
          acquisition_date: scene.acquisition_date,
          cloud_cover_pct: scene.cloud_cover_pct,
          assets: scene.assets,
          auto_process: true,
          ndvi_stress_threshold: Number(stressThreshold) || 0.35,
          min_component_pixels: 16,
          run_segmentation: true,
        }),
      });
      setUploadedImage(res.satellite_image);
      if (res.job) setActiveJob(res.job);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Automatic Sentinel-2 retrieval failed.");
    } finally {
      setAcquiringId(null);
    }
  };

  const handleFileChosen = (candidate: File | null) => {
    setError(null);
    if (!candidate) return;
    const lower = candidate.name.toLowerCase();
    if (!lower.endsWith(".tif") && !lower.endsWith(".tiff")) {
      setError("Only GeoTIFF (.tif, .tiff) files are supported. Server-side magic-byte validation also applies.");
      return;
    }
    setFile(candidate);
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || !selectedFieldId) {
      setError("Select a target field and a GeoTIFF raster file.");
      return;
    }
    if ((redBand.trim() === "") !== (nirBand.trim() === "")) {
      setError("Specify both Red and NIR band indices together, or leave both blank for automatic band detection.");
      return;
    }
    if (redBand.trim() !== "" && redBand.trim() === nirBand.trim()) {
      setError("Red Band and NIR Band cannot use the same band index.");
      return;
    }

    setError(null);
    setUploading(true);
    setUploadPct(0);
    setUploadedImage(null);
    setActiveJob(null);

    try {
      const form = new FormData();
      form.append("file", file);
      form.append("field_id", selectedFieldId);
      form.append("acquisition_date", acqDate);
      form.append("source_sensor", sensor);
      if (cloudCover !== "") form.append("cloud_cover_pct", cloudCover);
      if (redBand.trim() !== "" && nirBand.trim() !== "") {
        form.append("red_band", redBand.trim());
        form.append("nir_band", nirBand.trim());
      }
      form.append("auto_process", "false");

      const created = (await uploadSatelliteWithProgress(form, setUploadPct)) as SatelliteImage;
      setUploadedImage(created);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleSeparateBandUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFieldId || !redFile || !nirFile) {
      setError("Select a target field plus both Red (B04) and NIR (B08) GeoTIFF files.");
      return;
    }
    setError(null);
    setUploading(true);
    setUploadedImage(null);
    setActiveJob(null);

    try {
      const form = new FormData();
      form.append("red_file", redFile);
      form.append("nir_file", nirFile);
      if (greenFile) form.append("green_file", greenFile);
      if (blueFile) form.append("blue_file", blueFile);
      if (sclFile) form.append("scl_file", sclFile);
      form.append("field_id", selectedFieldId);
      form.append("acquisition_date", acqDate);
      form.append("source_sensor", sensor);
      if (cloudCover !== "") form.append("cloud_cover_pct", cloudCover);
      form.append("auto_process", "false");

      const headers: Record<string, string> = {};
      const csrf = getCsrfCookie();
      if (csrf) headers["X-CSRF-Token"] = csrf;

      const res = await fetch(`${API_BASE}/satellite-images/upload-bands`, {
        method: "POST",
        body: form,
        headers,
        credentials: "include",
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new ApiError(res.status, String(errBody?.detail || "Separate band upload failed."));
      }
      const created = (await res.json()) as SatelliteImage;
      setUploadedImage(created);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Band upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleRunAnalysis = async (targetImage: SatelliteImage, useJobOverrides: boolean) => {
    setError(null);
    const rawRed = useJobOverrides
      ? jobRedBand.trim()
      : targetImage.band_mapping_json?.red != null
        ? String(targetImage.band_mapping_json.red)
        : "";
    const rawNir = useJobOverrides
      ? jobNirBand.trim()
      : targetImage.band_mapping_json?.nir != null
        ? String(targetImage.band_mapping_json.nir)
        : "";

    if ((rawRed === "") !== (rawNir === "")) {
      setError("Specify both Red and NIR bands, or leave both blank for RGB/auto handling.");
      return;
    }

    const rNum = rawRed !== "" ? Number(rawRed) : null;
    const nNum = rawNir !== "" ? Number(rawNir) : null;

    if (rNum !== null && nNum !== null) {
      if (rNum === nNum) {
        setError("Red and NIR band numbers must be different.");
        return;
      }
      if (rNum < 1 || rNum > targetImage.band_count || nNum < 1 || nNum > targetImage.band_count) {
        setError(
          `Invalid band selection (Red=${rNum}, NIR=${nNum}) for raster with ${targetImage.band_count} band(s). ` +
            `Choose values within 1..${targetImage.band_count}, or clear both fields if NIR is absent.`
        );
        return;
      }
    }

    try {
      const job = await apiRequest<ProcessingJob>("/processing-jobs", {
        method: "POST",
        body: JSON.stringify({
          satellite_image_id: targetImage.id,
          red_band: rNum,
          nir_band: nNum,
          ndvi_stress_threshold: Number(stressThreshold) || 0.35,
          min_component_pixels: 16,
          run_segmentation: true,
        }),
      });
      setActiveJob(job);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to submit processing job.");
    }
  };

  return (
    <AppShell
      title="Satellite Data Acquisition & Processing"
      subtitle="Retrieve Sentinel-2 L2A scenes automatically via Copernicus STAC or upload GeoTIFF imagery into the unified pipeline"
    >
      <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader>
            <CardTitle>Dual Satellite Acquisition Workspace</CardTitle>
            <CardDescription>
              Both Path A (Automatic STAC) and Path B (Manual GeoTIFF) feed one unified preprocessing, NDVI, and U-Net
              pipeline.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {error && (
              <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700">{error}</div>
            )}

            <div className="space-y-1.5">
              <Label htmlFor="fieldSelect">Target Agricultural Field</Label>
              <select
                id="fieldSelect"
                className="flex h-10 w-full rounded-lg border border-input bg-white px-3 text-sm"
                value={selectedFieldId}
                onChange={(e) => setSelectedFieldId(e.target.value)}
                required
              >
                {fields.length === 0 ? (
                  <option value="">No fields yet — create one under Farms &amp; Fields</option>
                ) : (
                  fields.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name} ({f.crop_type})
                    </option>
                  ))
                )}
              </select>
            </div>

            <Tabs defaultValue="stac">
              <TabsList className="grid w-full grid-cols-3">
                <TabsTrigger value="stac">Auto Sentinel-2 (STAC)</TabsTrigger>
                <TabsTrigger value="multiband">Multiband GeoTIFF</TabsTrigger>
                <TabsTrigger value="separate">Separate Red &amp; NIR</TabsTrigger>
              </TabsList>

              {/* PATH A: AUTOMATIC SENTINEL-2 DISCOVERY & RETRIEVAL */}
              <TabsContent value="stac" className="space-y-4 pt-2">
                <form onSubmit={handleStacSearch} className="grid gap-3 sm:grid-cols-4">
                  <div className="space-y-1">
                    <Label htmlFor="stacStart">Start Date</Label>
                    <Input id="stacStart" type="date" value={stacStart} onChange={(e) => setStacStart(e.target.value)} required />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="stacEnd">End Date</Label>
                    <Input id="stacEnd" type="date" value={stacEnd} onChange={(e) => setStacEnd(e.target.value)} required />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="maxCloud">Max Cloud %</Label>
                    <Input
                      id="maxCloud"
                      type="number"
                      min={0}
                      max={100}
                      value={maxCloud}
                      onChange={(e) => setMaxCloud(e.target.value)}
                    />
                  </div>
                  <div className="flex items-end">
                    <Button type="submit" className="w-full" disabled={searchingStac || !selectedFieldId}>
                      <Search className="h-4 w-4" /> {searchingStac ? "Searching..." : "Discover"}
                    </Button>
                  </div>
                </form>

                {stacScenes.length > 0 && (
                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>Found {stacScenes.length} Sentinel-2 L2A scene(s)</span>
                      {stacProvider && <Badge variant="secondary">{stacProvider}</Badge>}
                    </div>
                    <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                      {stacScenes.map((scene) => (
                        <div
                          key={scene.stac_item_id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-earth-50 p-3 text-xs"
                        >
                          <div className="min-w-0">
                            <p className="truncate font-mono font-semibold text-canopy-950">{scene.stac_item_id}</p>
                            <p className="mt-0.5 flex items-center gap-2 text-muted-foreground">
                              <span>{scene.acquisition_date}</span>
                              <span>•</span>
                              <span className="inline-flex items-center gap-1">
                                <Cloud className="h-3 w-3" />
                                {scene.cloud_cover_pct !== null ? `${scene.cloud_cover_pct.toFixed(1)}%` : "N/A"}
                              </span>
                              <span>•</span>
                              <span>{scene.has_scl ? "B04+B08+SCL" : "B04+B08"}</span>
                            </p>
                          </div>
                          <Button
                            size="sm"
                            disabled={acquiringId !== null}
                            onClick={() => handleStacAcquire(scene)}
                          >
                            <Satellite className="h-3.5 w-3.5" />
                            {acquiringId === scene.stac_item_id ? "Retrieving..." : "Retrieve & Analyze"}
                          </Button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </TabsContent>

              {/* PATH B1: MULTIBAND GEOTIFF */}
              <TabsContent value="multiband" className="pt-2">
                <form onSubmit={handleUpload} className="space-y-4">
                  <div
                    onDragOver={(e) => {
                      e.preventDefault();
                      setDragOver(true);
                    }}
                    onDragLeave={() => setDragOver(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setDragOver(false);
                      handleFileChosen(e.dataTransfer.files?.[0] || null);
                    }}
                    className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed p-6 text-center transition-colors ${
                      dragOver ? "border-canopy-600 bg-canopy-50" : "border-border bg-earth-50"
                    }`}
                  >
                    <UploadCloud className="mb-2 h-8 w-8 text-canopy-700" />
                    <p className="text-sm font-medium text-canopy-950">
                      {file ? file.name : "Drag & drop multiband GeoTIFF (.tif / .tiff)"}
                    </p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {file ? `${formatBytes(file.size)} selected • Max 250 MB` : "Supports 2–16 bands with custom band assignment"}
                    </p>
                    <label className="mt-3 cursor-pointer rounded-lg border border-border bg-white px-4 py-1.5 text-xs font-medium shadow-sm hover:bg-canopy-50">
                      Browse GeoTIFF
                      <input
                        type="file"
                        accept=".tif,.tiff,image/tiff"
                        className="hidden"
                        onChange={(e) => handleFileChosen(e.target.files?.[0] || null)}
                      />
                    </label>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="space-y-1">
                      <Label htmlFor="acqDate">Acq. Date</Label>
                      <Input id="acqDate" type="date" value={acqDate} onChange={(e) => setAcqDate(e.target.value)} required />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="sensor">Sensor</Label>
                      <Input id="sensor" value={sensor} onChange={(e) => setSensor(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="cloudCoverInput">Cloud Cover %</Label>
                      <Input
                        id="cloudCoverInput"
                        type="number"
                        min={0}
                        max={100}
                        step={0.5}
                        value={cloudCover}
                        onChange={(e) => setCloudCover(e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="grid gap-3 sm:grid-cols-4">
                    <div className="space-y-1 sm:col-span-2">
                      <Label htmlFor="bandPreset">Band Mapping Preset</Label>
                      <select
                        id="bandPreset"
                        className="flex h-10 w-full rounded-lg border border-input bg-white px-3 text-xs"
                        value={bandPreset}
                        onChange={(e) =>
                          applyBandPreset(
                            e.target.value as "auto" | "s2_4band" | "cir_3band" | "two_band" | "rgb_only"
                          )
                        }
                      >
                        <option value="auto">Auto-detect from GeoTIFF header</option>
                        <option value="s2_4band">4+ Band MSI (Red=3, NIR=4)</option>
                        <option value="cir_3band">3-Band CIR / False Color (Red=1, NIR=3)</option>
                        <option value="two_band">2-Band Stack (Red=1, NIR=2)</option>
                        <option value="rgb_only">3-Band RGB Visual Only (No NIR)</option>
                      </select>
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="redBand">Red Band #</Label>
                      <Input
                        id="redBand"
                        type="number"
                        min={1}
                        max={16}
                        placeholder="Auto"
                        value={redBand}
                        onChange={(e) => {
                          setBandPreset("auto");
                          setRedBand(e.target.value);
                        }}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="nirBand">NIR Band #</Label>
                      <Input
                        id="nirBand"
                        type="number"
                        min={1}
                        max={16}
                        placeholder="Auto"
                        value={nirBand}
                        onChange={(e) => {
                          setBandPreset("auto");
                          setNirBand(e.target.value);
                        }}
                      />
                    </div>
                  </div>

                  {uploading && (
                    <div className="space-y-1.5">
                      <div className="flex justify-between text-xs">
                        <span>Uploading &amp; validating GeoTIFF...</span>
                        <span className="font-mono">{uploadPct}%</span>
                      </div>
                      <Progress value={uploadPct} />
                    </div>
                  )}

                  <Button type="submit" disabled={uploading || !file || !selectedFieldId} className="w-full">
                    {uploading ? "Uploading..." : "Validate & Store Multiband GeoTIFF"}
                  </Button>
                </form>
              </TabsContent>

              {/* PATH B2: SEPARATE RED & NIR BANDS */}
              <TabsContent value="separate" className="pt-2">
                <form onSubmit={handleSeparateBandUpload} className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <Label>Red Band GeoTIFF (e.g., B04) *</Label>
                      <Input type="file" accept=".tif,.tiff" required onChange={(e) => setRedFile(e.target.files?.[0] || null)} />
                    </div>
                    <div className="space-y-1">
                      <Label>NIR Band GeoTIFF (e.g., B08) *</Label>
                      <Input type="file" accept=".tif,.tiff" required onChange={(e) => setNirFile(e.target.files?.[0] || null)} />
                    </div>
                    <div className="space-y-1">
                      <Label>Green Band (B03, Optional)</Label>
                      <Input type="file" accept=".tif,.tiff" onChange={(e) => setGreenFile(e.target.files?.[0] || null)} />
                    </div>
                    <div className="space-y-1">
                      <Label>Blue Band (B02, Optional)</Label>
                      <Input type="file" accept=".tif,.tiff" onChange={(e) => setBlueFile(e.target.files?.[0] || null)} />
                    </div>
                    <div className="space-y-1">
                      <Label>SCL Cloud Mask (Optional)</Label>
                      <Input type="file" accept=".tif,.tiff" onChange={(e) => setSclFile(e.target.files?.[0] || null)} />
                    </div>
                    <div className="space-y-1">
                      <Label>Acquisition Date</Label>
                      <Input type="date" value={acqDate} onChange={(e) => setAcqDate(e.target.value)} required />
                    </div>
                  </div>
                  <Button type="submit" disabled={uploading || !redFile || !nirFile || !selectedFieldId} className="w-full">
                    {uploading ? "Aligning & Stacking Bands..." : "Align, Clip & Store Separate Bands"}
                  </Button>
                </form>
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>

        {/* Right Column: Validation, Composite Preview, Job Progress & Observations */}
        <div className="space-y-5 lg:col-span-5">
          {uploadedImage && (
            <Card className="border-emerald-200 bg-emerald-50/40">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                    Validated Raster Metadata
                  </CardTitle>
                  <Badge variant="success">{uploadedImage.acquisition_mode || uploadedImage.upload_status}</Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <div className="grid grid-cols-2 gap-2 rounded-lg bg-white p-3">
                  <span className="text-muted-foreground">Dimensions:</span>
                  <span className="font-mono font-medium">
                    {uploadedImage.width_px} × {uploadedImage.height_px} px
                  </span>
                  <span className="text-muted-foreground">Spectral Bands:</span>
                  <span className="font-mono font-medium">{uploadedImage.band_count}</span>
                  <span className="text-muted-foreground">CRS:</span>
                  <span className="font-mono font-medium">EPSG:{uploadedImage.crs_epsg || "Unknown"}</span>
                  <span className="text-muted-foreground">SHA-256:</span>
                  <span className="truncate font-mono">{uploadedImage.sha256_checksum}</span>
                </div>
                {uploadedImage.validation_notes && (
                  <p className="text-muted-foreground">{uploadedImage.validation_notes}</p>
                )}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-canopy-950">Raster Composite Preview</span>
                    <div className="inline-flex rounded-md border border-border bg-white p-0.5 text-[11px]">
                      <button
                        type="button"
                        onClick={() => setPreviewComposite("true_color")}
                        className={`rounded px-2 py-0.5 ${
                          previewComposite === "true_color" ? "bg-canopy-800 text-white" : "text-muted-foreground"
                        }`}
                      >
                        True Color
                      </button>
                      <button
                        type="button"
                        onClick={() => setPreviewComposite("false_color")}
                        className={`rounded px-2 py-0.5 ${
                          previewComposite === "false_color" ? "bg-canopy-800 text-white" : "text-muted-foreground"
                        }`}
                      >
                        False Color (NIR)
                      </button>
                    </div>
                  </div>
                  <AuthenticatedImage
                    srcPath={
                      previewComposite === "false_color"
                        ? uploadedImage.false_color_preview_url ||
                          `/api/satellite-images/${uploadedImage.id}/preview?composite=false_color`
                        : uploadedImage.true_color_preview_url ||
                          `/api/satellite-images/${uploadedImage.id}/preview?composite=true_color`
                    }
                    alt="Uploaded satellite composite preview"
                    className="h-44 w-full rounded-lg border border-border bg-canopy-950 object-contain"
                  />
                </div>
                {!activeJob && (
                  <div className="space-y-2.5 rounded-lg border border-border bg-white p-3">
                    <div className="grid grid-cols-3 gap-2">
                      <div className="space-y-1">
                        <Label className="text-[11px]">Red Band (1..{uploadedImage.band_count})</Label>
                        <Input
                          type="number"
                          min={1}
                          max={uploadedImage.band_count}
                          placeholder="None"
                          value={jobRedBand}
                          onChange={(e) => setJobRedBand(e.target.value)}
                          className="h-8 text-xs"
                        />
                      </div>
                      <div className="space-y-1">
                        <Label className="text-[11px]">NIR Band (1..{uploadedImage.band_count})</Label>
                        <Input
                          type="number"
                          min={1}
                          max={uploadedImage.band_count}
                          placeholder="None"
                          value={jobNirBand}
                          onChange={(e) => setJobNirBand(e.target.value)}
                          className="h-8 text-xs"
                        />
                      </div>
                      <div className="space-y-1">
                        <Label className="text-[11px]">NDVI Stress &lt;</Label>
                        <Input
                          type="number"
                          min={-0.5}
                          max={0.9}
                          step={0.05}
                          value={stressThreshold}
                          onChange={(e) => setStressThreshold(e.target.value)}
                          className="h-8 text-xs"
                        />
                      </div>
                    </div>
                    <Button className="w-full" onClick={() => handleRunAnalysis(uploadedImage, true)}>
                      <Play className="h-4 w-4" /> Submit NDVI &amp; U-Net Analysis Job
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {activeJob && (
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm">Processing Job Status</CardTitle>
                  <Badge
                    variant={
                      activeJob.status === "completed"
                        ? "success"
                        : activeJob.status === "failed"
                          ? "destructive"
                          : "warning"
                    }
                  >
                    {activeJob.status}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                <p className="font-medium text-canopy-950">{activeJob.current_stage}</p>
                <Progress value={activeJob.progress_pct} />
                {activeJob.error_message && <p className="text-red-700">{activeJob.error_message}</p>}
                {activeJob.status === "completed" && (
                  <div className="flex gap-2 pt-1">
                    <Button size="sm" asChild>
                      <Link href="/map">Inspect on Map</Link>
                    </Button>
                    <Button size="sm" variant="outline" asChild>
                      <Link href="/ndvi">View NDVI</Link>
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <FileCode2 className="h-4 w-4 text-canopy-700" />
                Stored Satellite Observations ({images.length})
              </CardTitle>
            </CardHeader>
            <CardContent className="max-h-80 space-y-2.5 overflow-y-auto text-xs">
              {images.length === 0 ? (
                <p className="py-4 text-center text-muted-foreground">No satellite scenes acquired yet.</p>
              ) : (
                images.map((img) => (
                  <div key={img.id} className="flex items-center justify-between gap-2 rounded-lg border border-border p-2.5">
                    <div className="min-w-0">
                      <p className="truncate font-medium text-canopy-950">{img.original_filename}</p>
                      <p className="text-muted-foreground">
                        {img.acquisition_date} • {img.band_count} bands • {img.acquisition_mode || "manual"}
                      </p>
                    </div>
                    <Button size="sm" variant="outline" onClick={() => handleRunAnalysis(img, false)}>
                      Analyze
                    </Button>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </AppShell>
  );
}
