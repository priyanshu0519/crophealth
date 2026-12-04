"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Check,
  Copy,
  Edit3,
  FileUp,
  LandPlot,
  Link2,
  MapPin,
  Plus,
  Share2,
  Trash2,
  UploadCloud,
  UserPlus,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { BoundaryDrawerMap } from "@/components/maps/BoundaryDrawerMap";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { apiRequest, ApiError } from "@/lib/api";
import { formatArea, formatNdvi } from "@/lib/utils";
import type { AgriculturalField, Farm, FarmShare, PublicShareLink } from "@/types/api";

const DEFAULT_POLYGON = JSON.stringify(
  {
    type: "Polygon",
    coordinates: [
      [
        [77.205, 28.61],
        [77.213, 28.61],
        [77.213, 28.617],
        [77.205, 28.617],
        [77.205, 28.61],
      ],
    ],
  },
  null,
  2
);

export default function FarmsPage() {
  const [farms, setFarms] = useState<Farm[]>([]);
  const [fields, setFields] = useState<AgriculturalField[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // Create Farm form
  const [farmName, setFarmName] = useState("");
  const [farmRegion, setFarmRegion] = useState("");
  const [farmCountry, setFarmCountry] = useState("India");

  // Create Field form
  const [targetFarmId, setTargetFarmId] = useState("");
  const [fieldName, setFieldName] = useState("");
  const [cropType, setCropType] = useState("Wheat");
  const [plantingDate, setPlantingDate] = useState("");
  const [fieldNotes, setFieldNotes] = useState("");
  const [boundaryMode, setBoundaryMode] = useState<"draw" | "upload" | "json">("draw");
  const [boundaryJson, setBoundaryJson] = useState(DEFAULT_POLYGON);

  // Edit Field inline state
  const [editingField, setEditingField] = useState<AgriculturalField | null>(null);
  const [editName, setEditName] = useState("");
  const [editCrop, setEditCrop] = useState("");
  const [editPlantingDate, setEditPlantingDate] = useState("");
  const [editNotes, setEditNotes] = useState("");

  // Sharing & Public Link state
  const [sharingFarm, setSharingFarm] = useState<Farm | null>(null);
  const [shares, setShares] = useState<FarmShare[]>([]);
  const [publicLinks, setPublicLinks] = useState<PublicShareLink[]>([]);
  const [shareEmail, setShareEmail] = useState("");
  const [shareRole, setShareRole] = useState<"viewer" | "analyst" | "editor" | "owner">("viewer");
  const [publicLabel, setPublicLabel] = useState("");
  const [newShareUrl, setNewShareUrl] = useState<string | null>(null);
  const [copiedUrl, setCopiedUrl] = useState(false);

  const loadAll = useCallback(async () => {
    const [fm, fl] = await Promise.all([
      apiRequest<Farm[]>("/farms"),
      apiRequest<AgriculturalField[]>("/fields"),
    ]);
    setFarms(fm);
    setFields(fl);
    setTargetFarmId((prev) => {
      if (prev || fm.length === 0) return prev;
      const editable = fm.find((item) => item.access_role === "owner" || item.access_role === "editor") || fm[0];
      return editable.id;
    });
  }, []);

  useEffect(() => {
    loadAll().catch(() => {});
  }, [loadAll]);

  const loadSharingDetails = async (farm: Farm) => {
    setSharingFarm(farm);
    setNewShareUrl(null);
    setError(null);
    try {
      const [s, l] = await Promise.all([
        apiRequest<FarmShare[]>(`/farms/${farm.id}/shares`),
        apiRequest<PublicShareLink[]>(`/farms/${farm.id}/public-links`),
      ]);
      setShares(s);
      setPublicLinks(l);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to load sharing settings.");
    }
  };

  const handleCreateFarm = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    try {
      const created = await apiRequest<Farm>("/farms", {
        method: "POST",
        body: JSON.stringify({ name: farmName, region: farmRegion, country: farmCountry }),
      });
      setFarmName("");
      setFarmRegion("");
      setTargetFarmId(created.id);
      setStatusMsg(`Farm "${created.name}" created (private by default).`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to create farm.");
    }
  };

  const handleCreateField = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setStatusMsg(null);
    try {
      const parsed = JSON.parse(boundaryJson);
      await apiRequest<AgriculturalField>("/fields", {
        method: "POST",
        body: JSON.stringify({
          farm_id: targetFarmId,
          name: fieldName,
          crop_type: cropType,
          planting_date: plantingDate || null,
          notes: fieldNotes || null,
          boundary: parsed,
        }),
      });
      setFieldName("");
      setPlantingDate("");
      setFieldNotes("");
      setStatusMsg("Agricultural field saved to PostGIS.");
      await loadAll();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : err instanceof SyntaxError
            ? "Invalid GeoJSON syntax."
            : "Failed to create field."
      );
    }
  };

  const startEditField = (fld: AgriculturalField) => {
    setEditingField(fld);
    setEditName(fld.name);
    setEditCrop(fld.crop_type);
    setEditPlantingDate(fld.planting_date || "");
    setEditNotes(fld.notes || "");
  };

  const handleSaveFieldEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingField) return;
    setError(null);
    try {
      await apiRequest<AgriculturalField>(`/fields/${editingField.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: editName,
          crop_type: editCrop,
          planting_date: editPlantingDate || null,
          notes: editNotes || null,
        }),
      });
      setEditingField(null);
      setStatusMsg("Field metadata updated.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update field.");
    }
  };

  const handleGeoJsonFile = async (file: File | null) => {
    if (!file) return;
    setError(null);
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      let geom = parsed;
      if (parsed?.type === "FeatureCollection" && Array.isArray(parsed.features) && parsed.features[0]?.geometry) {
        geom = parsed.features[0].geometry;
      } else if (parsed?.type === "Feature" && parsed.geometry) {
        geom = parsed.geometry;
      }
      if (!geom || !["Polygon", "MultiPolygon"].includes(geom.type)) {
        setError("GeoJSON file must contain a Polygon or MultiPolygon geometry.");
        return;
      }
      setBoundaryJson(JSON.stringify(geom, null, 2));
    } catch {
      setError("Could not parse GeoJSON boundary file.");
    }
  };

  const handleDeleteField = async (fieldId: string) => {
    setError(null);
    try {
      await apiRequest(`/fields/${fieldId}`, { method: "DELETE" });
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Cannot delete field.");
    }
  };

  const handleGrantShare = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sharingFarm || !shareEmail.trim()) return;
    setError(null);
    try {
      await apiRequest<FarmShare>(`/farms/${sharingFarm.id}/shares`, {
        method: "POST",
        body: JSON.stringify({ user_email: shareEmail.trim(), role: shareRole }),
      });
      setShareEmail("");
      await loadSharingDetails(sharingFarm);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to share farm.");
    }
  };

  const handleRevokeShare = async (shareId: string) => {
    if (!sharingFarm) return;
    try {
      await apiRequest(`/farms/${sharingFarm.id}/shares/${shareId}`, { method: "DELETE" });
      await loadSharingDetails(sharingFarm);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to revoke share.");
    }
  };

  const handleCreatePublicLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!sharingFarm) return;
    setError(null);
    try {
      const created = await apiRequest<PublicShareLink>(`/farms/${sharingFarm.id}/public-links`, {
        method: "POST",
        body: JSON.stringify({ label: publicLabel.trim() || null, expires_in_days: 30 }),
      });
      setPublicLabel("");
      if (created.share_token && typeof window !== "undefined") {
        setNewShareUrl(`${window.location.origin}/shared/${created.share_token}`);
      }
      await loadSharingDetails(sharingFarm);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to create public share link.");
    }
  };

  const handleRevokePublicLink = async (linkId: string) => {
    if (!sharingFarm) return;
    try {
      await apiRequest(`/farms/${sharingFarm.id}/public-links/${linkId}`, { method: "DELETE" });
      await loadSharingDetails(sharingFarm);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Unable to revoke public link.");
    }
  };

  return (
    <AppShell
      title="Farms, Boundaries & Collaboration"
      subtitle="Search any location, draw or upload PostGIS boundaries, manage crop metadata, and share access securely"
    >
      <div className="space-y-6">
        {error && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700">{error}</div>
        )}
        {statusMsg && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
            {statusMsg}
          </div>
        )}

        <div className="grid gap-6 lg:grid-cols-2">
          {/* Add Farm */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <LandPlot className="h-4 w-4 text-canopy-700" />
                Register Private Farm
              </CardTitle>
              <CardDescription>All new farms are private by default until explicitly shared</CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleCreateFarm} className="space-y-3">
                <div className="space-y-1">
                  <Label htmlFor="farmName">Farm Name</Label>
                  <Input
                    id="farmName"
                    required
                    value={farmName}
                    onChange={(e) => setFarmName(e.target.value)}
                    placeholder="Green Valley Precision Farm"
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="farmRegion">Region / District</Label>
                    <Input
                      id="farmRegion"
                      required
                      value={farmRegion}
                      onChange={(e) => setFarmRegion(e.target.value)}
                      placeholder="Ludhiana, Punjab"
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="farmCountry">Country</Label>
                    <Input
                      id="farmCountry"
                      required
                      value={farmCountry}
                      onChange={(e) => setFarmCountry(e.target.value)}
                    />
                  </div>
                </div>
                <Button type="submit" className="w-full">
                  <Plus className="h-4 w-4" /> Create Farm
                </Button>
              </form>
            </CardContent>
          </Card>

          {/* Add Field */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-sm">
                <MapPin className="h-4 w-4 text-canopy-700" />
                Add Agricultural Field Boundary
              </CardTitle>
              <CardDescription>Search any geographical location, draw polygon AOI, or upload GeoJSON</CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleCreateField} className="space-y-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label>Farm</Label>
                    <select
                      className="flex h-10 w-full rounded-lg border border-input bg-white px-2.5 text-xs"
                      value={targetFarmId}
                      onChange={(e) => setTargetFarmId(e.target.value)}
                      required
                    >
                      {farms.map((fm) => (
                        <option key={fm.id} value={fm.id}>
                          {fm.name} ({fm.access_role || "owner"})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="fieldName">Field Name</Label>
                    <Input
                      id="fieldName"
                      required
                      value={fieldName}
                      onChange={(e) => setFieldName(e.target.value)}
                      placeholder="North Plot A"
                    />
                  </div>
                </div>

                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="space-y-1">
                    <Label htmlFor="cropType">Crop Type</Label>
                    <Input
                      id="cropType"
                      required
                      value={cropType}
                      onChange={(e) => setCropType(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="plantingDate">Sowing Date (Optional)</Label>
                    <Input
                      id="plantingDate"
                      type="date"
                      value={plantingDate}
                      onChange={(e) => setPlantingDate(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="fieldNotes">Notes (Optional)</Label>
                    <Input
                      id="fieldNotes"
                      value={fieldNotes}
                      onChange={(e) => setFieldNotes(e.target.value)}
                      placeholder="Irrigated plot"
                    />
                  </div>
                </div>

                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Label>Field Boundary AOI (WGS84)</Label>
                    <div className="inline-flex rounded-lg border border-border bg-earth-50 p-0.5 text-[11px]">
                      {(
                        [
                          { id: "draw", label: "Draw on Map" },
                          { id: "upload", label: "Upload GeoJSON" },
                          { id: "json", label: "Edit Raw JSON" },
                        ] as const
                      ).map((tab) => (
                        <button
                          key={tab.id}
                          type="button"
                          onClick={() => setBoundaryMode(tab.id)}
                          className={`rounded-md px-2.5 py-1 font-medium transition ${
                            boundaryMode === tab.id
                              ? "bg-canopy-800 text-white"
                              : "text-muted-foreground hover:text-foreground"
                          }`}
                        >
                          {tab.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  {boundaryMode === "draw" && <BoundaryDrawerMap onPolygonChange={setBoundaryJson} />}

                  {boundaryMode === "upload" && (
                    <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed border-border bg-earth-50 p-5 text-center text-xs hover:border-canopy-600">
                      <FileUp className="mb-2 h-6 w-6 text-canopy-700" />
                      <span className="font-medium text-canopy-950">Upload .geojson or .json boundary file</span>
                      <span className="mt-1 text-muted-foreground">
                        Supports GeoJSON Polygon, MultiPolygon, Feature, or FeatureCollection
                      </span>
                      <input
                        type="file"
                        accept=".geojson,.json,application/geo+json,application/json"
                        className="hidden"
                        onChange={(e) => handleGeoJsonFile(e.target.files?.[0] || null)}
                      />
                    </label>
                  )}

                  {boundaryMode === "json" && (
                    <textarea
                      id="geojson"
                      rows={5}
                      className="w-full rounded-lg border border-input bg-white p-2.5 font-mono text-[11px]"
                      value={boundaryJson}
                      onChange={(e) => setBoundaryJson(e.target.value)}
                    />
                  )}
                </div>

                <Button type="submit" className="w-full" disabled={!targetFarmId}>
                  <Plus className="h-4 w-4" /> Save Field Boundary
                </Button>
              </form>
            </CardContent>
          </Card>
        </div>

        {/* Registered Farms & Sharing Controls */}
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Your Farms &amp; Access Control ({farms.length})</CardTitle>
            <CardDescription>Private by default — share selectively with collaborators or read-only links</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {farms.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">
                No farms yet. Create your first private farm above to start monitoring.
              </p>
            ) : (
              <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                {farms.map((fm) => (
                  <div key={fm.id} className="flex flex-col justify-between rounded-xl border border-border bg-white p-4 text-xs">
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="font-semibold text-canopy-950">{fm.name}</p>
                          <p className="text-muted-foreground">
                            {fm.region}, {fm.country}
                          </p>
                        </div>
                        <Badge variant="secondary" className="capitalize">
                          {fm.access_role || "owner"}
                        </Badge>
                      </div>
                      <p className="mt-2 font-mono text-[11px] text-muted-foreground">
                        {fm.field_count} fields • {formatArea(fm.total_area_ha)}
                      </p>
                    </div>
                    {fm.access_role === "owner" && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="mt-3 w-full"
                        onClick={() => loadSharingDetails(fm)}
                      >
                        <Share2 className="h-3.5 w-3.5" /> Manage Sharing &amp; Links
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Farm Sharing Drawer / Card */}
            {sharingFarm && (
              <div className="rounded-xl border border-canopy-700/25 bg-canopy-50/50 p-4 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-canopy-950">
                      Sharing &amp; Public Read-Only Links — {sharingFarm.name}
                    </h3>
                    <p className="text-xs text-muted-foreground">
                      All share grants and revocations are recorded in the security audit log.
                    </p>
                  </div>
                  <Button size="sm" variant="ghost" onClick={() => setSharingFarm(null)}>
                    Close
                  </Button>
                </div>

                <div className="grid gap-4 lg:grid-cols-2">
                  {/* User-to-User Sharing */}
                  <div className="space-y-3 rounded-lg border border-border bg-white p-3.5 text-xs">
                    <p className="flex items-center gap-1.5 font-semibold text-canopy-950">
                      <UserPlus className="h-3.5 w-3.5 text-canopy-700" />
                      Share with Collaborator
                    </p>
                    <form onSubmit={handleGrantShare} className="flex flex-wrap gap-2">
                      <Input
                        type="email"
                        required
                        placeholder="colleague@example.com"
                        value={shareEmail}
                        onChange={(e) => setShareEmail(e.target.value)}
                        className="h-8 flex-1 text-xs"
                      />
                      <select
                        className="h-8 rounded-md border border-input bg-white px-2 text-xs"
                        value={shareRole}
                        onChange={(e) => setShareRole(e.target.value as "viewer" | "analyst" | "editor" | "owner")}
                      >
                        <option value="viewer">Viewer</option>
                        <option value="analyst">Analyst</option>
                        <option value="editor">Editor</option>
                        <option value="owner">Owner</option>
                      </select>
                      <Button size="sm" type="submit" className="h-8">
                        Share
                      </Button>
                    </form>
                    <div className="space-y-1.5">
                      {shares.length === 0 ? (
                        <p className="text-muted-foreground">Private — not shared with other users.</p>
                      ) : (
                        shares.map((s) => (
                          <div key={s.id} className="flex items-center justify-between rounded border border-border px-2.5 py-1.5">
                            <div>
                              <span className="font-medium">{s.user_name}</span>{" "}
                              <span className="font-mono text-[11px] text-muted-foreground">({s.user_email})</span>
                            </div>
                            <div className="flex items-center gap-2">
                              <Badge variant="secondary" className="capitalize">
                                {s.role}
                              </Badge>
                              <button
                                type="button"
                                onClick={() => handleRevokeShare(s.id)}
                                className="text-red-600 hover:underline"
                              >
                                Revoke
                              </button>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </div>

                  {/* Public Read-Only Links */}
                  <div className="space-y-3 rounded-lg border border-border bg-white p-3.5 text-xs">
                    <p className="flex items-center gap-1.5 font-semibold text-canopy-950">
                      <Link2 className="h-3.5 w-3.5 text-canopy-700" />
                      Public Read-Only Links (No Owner PII)
                    </p>
                    <form onSubmit={handleCreatePublicLink} className="flex gap-2">
                      <Input
                        placeholder="Label (e.g., Agronomist Review)"
                        value={publicLabel}
                        onChange={(e) => setPublicLabel(e.target.value)}
                        className="h-8 flex-1 text-xs"
                      />
                      <Button size="sm" type="submit" className="h-8">
                        Generate Link
                      </Button>
                    </form>
                    {newShareUrl && (
                      <div className="flex items-center justify-between gap-2 rounded border border-emerald-200 bg-emerald-50 p-2">
                        <span className="truncate font-mono text-[11px] text-emerald-900">{newShareUrl}</span>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 px-2 text-[11px]"
                          onClick={() => {
                            navigator.clipboard?.writeText(newShareUrl);
                            setCopiedUrl(true);
                            setTimeout(() => setCopiedUrl(false), 2000);
                          }}
                        >
                          {copiedUrl ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                          {copiedUrl ? "Copied" : "Copy"}
                        </Button>
                      </div>
                    )}
                    <div className="space-y-1.5">
                      {publicLinks.filter((l) => l.is_active).length === 0 ? (
                        <p className="text-muted-foreground">No active public read-only links.</p>
                      ) : (
                        publicLinks
                          .filter((l) => l.is_active)
                          .map((lnk) => (
                            <div
                              key={lnk.id}
                              className="flex items-center justify-between rounded border border-border px-2.5 py-1.5"
                            >
                              <div>
                                <span className="font-medium">{lnk.label || "Read-Only Link"}</span>{" "}
                                <span className="font-mono text-[11px] text-muted-foreground">
                                  ({lnk.token_prefix}...)
                                </span>
                              </div>
                              <button
                                type="button"
                                onClick={() => handleRevokePublicLink(lnk.id)}
                                className="text-red-600 hover:underline"
                              >
                                Revoke
                              </button>
                            </div>
                          ))
                      )}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Edit Field Modal/Panel */}
        {editingField && (
          <Card className="border-canopy-700/30 bg-canopy-50/40">
            <CardHeader className="pb-3">
              <CardTitle className="text-sm">Edit Field Metadata — {editingField.name}</CardTitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSaveFieldEdit} className="grid gap-3 sm:grid-cols-4">
                <Input value={editName} onChange={(e) => setEditName(e.target.value)} required placeholder="Field name" />
                <Input value={editCrop} onChange={(e) => setEditCrop(e.target.value)} required placeholder="Crop type" />
                <Input
                  type="date"
                  value={editPlantingDate}
                  onChange={(e) => setEditPlantingDate(e.target.value)}
                />
                <div className="flex gap-2">
                  <Input value={editNotes} onChange={(e) => setEditNotes(e.target.value)} placeholder="Notes" />
                  <Button type="submit" size="sm">
                    Save
                  </Button>
                  <Button type="button" size="sm" variant="ghost" onClick={() => setEditingField(null)}>
                    Cancel
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>
        )}

        {/* Fields List */}
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Registered Agricultural Fields ({fields.length})</CardTitle>
          </CardHeader>
          <CardContent>
            {fields.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">
                No fields registered yet. Draw or upload a polygon above.
              </p>
            ) : (
              <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
                {fields.map((fld) => (
                  <div key={fld.id} className="flex flex-col justify-between rounded-xl border border-border bg-white p-4">
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <p className="font-semibold text-canopy-950">{fld.name}</p>
                          <p className="text-xs text-muted-foreground">
                            {fld.farm_name} • {fld.crop_type}
                            {fld.planting_date ? ` • Sown ${fld.planting_date}` : ""}
                          </p>
                        </div>
                      </div>
                      <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg bg-canopy-50 p-2.5 text-xs">
                        <div>
                          <p className="text-muted-foreground">Area</p>
                          <p className="font-mono font-semibold">{formatArea(fld.area_ha)}</p>
                        </div>
                        <div>
                          <p className="text-muted-foreground">Latest NDVI</p>
                          <p className="font-mono font-semibold">{formatNdvi(fld.latest_ndvi)}</p>
                        </div>
                        <div>
                          <p className="text-muted-foreground">Affected</p>
                          <p className="font-mono font-semibold text-orange-700">
                            {fld.latest_affected_pct !== null ? `${fld.latest_affected_pct.toFixed(1)}%` : "—"}
                          </p>
                        </div>
                      </div>
                    </div>
                    <div className="mt-4 flex items-center justify-between gap-2">
                      <div className="flex gap-2">
                        <Button size="sm" variant="outline" asChild>
                          <Link href="/map">Map</Link>
                        </Button>
                        <Button size="sm" variant="outline" asChild>
                          <Link href="/upload">
                            <UploadCloud className="h-3.5 w-3.5" /> Imagery
                          </Link>
                        </Button>
                      </div>
                      <div className="flex gap-1">
                        <Button
                          size="icon"
                          variant="ghost"
                          className="h-8 w-8 text-canopy-800"
                          onClick={() => startEditField(fld)}
                          aria-label="Edit field"
                        >
                          <Edit3 className="h-4 w-4" />
                        </Button>
                        <Button
                          size="icon"
                          variant="ghost"
                          className="h-8 w-8 text-red-600 hover:bg-red-50"
                          onClick={() => handleDeleteField(fld.id)}
                          aria-label="Delete field"
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
