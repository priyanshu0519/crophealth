"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { FileSpreadsheet, FileText, Plus } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { AreaBreakdownChart, NDVITrendChart } from "@/components/charts/AnalyticsCharts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiRequest, ApiError, authenticatedDownload } from "@/lib/api";
import { formatNdvi } from "@/lib/utils";
import type { AgriculturalField, CropHealthReport, DashboardSummary, FieldHistoryResponse } from "@/types/api";

export default function AnalyticsReportsPage() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [fields, setFields] = useState<AgriculturalField[]>([]);
  const [reports, setReports] = useState<CropHealthReport[]>([]);
  const [selectedFieldId, setSelectedFieldId] = useState("");
  const [fieldHistory, setFieldHistory] = useState<FieldHistoryResponse | null>(null);
  const [reportTitle, setReportTitle] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    const [dash, flds, reps] = await Promise.all([
      apiRequest<DashboardSummary>("/analytics/dashboard"),
      apiRequest<AgriculturalField[]>("/fields"),
      apiRequest<CropHealthReport[]>("/reports"),
    ]);
    setSummary(dash);
    setFields(flds);
    setReports(reps);
    setSelectedFieldId((prev) => prev || (flds.length > 0 ? flds[0].id : ""));
  }, []);

  useEffect(() => {
    loadData().catch(() => {});
  }, [loadData]);

  useEffect(() => {
    if (!selectedFieldId) {
      setFieldHistory(null);
      return;
    }
    apiRequest<FieldHistoryResponse>(`/analytics/field/${selectedFieldId}/history`)
      .then(setFieldHistory)
      .catch(() => setFieldHistory(null));
  }, [selectedFieldId]);

  const fieldAreaData = useMemo(
    () =>
      summary?.recent_analyses
        .filter((n) => n.is_available)
        .map((n) => ({
          name: `${(n.field_name || "Field").slice(0, 14)} (${n.acquisition_date || ""})`,
          healthy_area_ha: n.healthy_area_ha,
          stressed_area_ha: Number((n.moderate_stress_area_ha + n.severe_stress_area_ha).toFixed(3)),
        })) || [],
    [summary]
  );

  const handleGenerateReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFieldId || !reportTitle.trim()) return;
    setError(null);
    setCreating(true);
    try {
      await apiRequest<CropHealthReport>("/reports", {
        method: "POST",
        body: JSON.stringify({
          field_id: selectedFieldId,
          title: reportTitle.trim(),
        }),
      });
      setReportTitle("");
      await loadData();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to create report.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <AppShell
      title="Analytics & Crop Health Reports"
      subtitle="Historical NDVI comparisons, healthy vs affected area breakdowns, and downloadable PDF/CSV briefs"
    >
      <div className="space-y-6">
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-sm">Historical NDVI Trend</CardTitle>
              <CardDescription>Temporal mean NDVI across monitored agricultural fields</CardDescription>
            </CardHeader>
            <CardContent>
              <NDVITrendChart data={summary?.ndvi_trend || []} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-sm">Healthy vs Candidate Stressed Area (ha)</CardTitle>
              <CardDescription>Projected hectare breakdown per observation run</CardDescription>
            </CardHeader>
            <CardContent>
              <AreaBreakdownChart data={fieldAreaData} />
            </CardContent>
          </Card>
        </div>

        {/* Per-Field Historical Monitoring */}
        {fieldHistory && (
          <Card>
            <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-2">
              <div>
                <CardTitle className="text-sm">Historical Field Monitoring — {fieldHistory.field_name}</CardTitle>
                <CardDescription>
                  {fieldHistory.crop_type} • {fieldHistory.area_ha.toFixed(2)} ha •{" "}
                  {fieldHistory.ndvi_series.length} observation(s)
                </CardDescription>
              </div>
              <select
                className="rounded-lg border border-input bg-white px-3 py-1.5 text-xs"
                value={selectedFieldId}
                onChange={(e) => setSelectedFieldId(e.target.value)}
              >
                {fields.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
            </CardHeader>
            <CardContent>
              {fieldHistory.ndvi_series.length === 0 ? (
                <p className="py-4 text-center text-xs text-muted-foreground">
                  No historical observations recorded for this field yet.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="py-2 pr-3 font-medium">Acquisition Date</th>
                        <th className="py-2 pr-3 font-medium">Mean NDVI</th>
                        <th className="py-2 pr-3 font-medium">Healthy (ha)</th>
                        <th className="py-2 pr-3 font-medium">Moderate/Severe (ha)</th>
                        <th className="py-2 font-medium">Valid Pixel %</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {fieldHistory.ndvi_series.map((row) => (
                        <tr key={row.id}>
                          <td className="py-2 pr-3 font-mono">{row.acquisition_date}</td>
                          <td className="py-2 pr-3 font-mono font-semibold">{formatNdvi(row.mean_ndvi)}</td>
                          <td className="py-2 pr-3 font-mono text-emerald-700">{row.healthy_area_ha.toFixed(3)}</td>
                          <td className="py-2 pr-3 font-mono text-orange-700">
                            {(row.moderate_stress_area_ha + row.severe_stress_area_ha).toFixed(3)}
                          </td>
                          <td className="py-2 font-mono">{row.valid_pixel_pct.toFixed(1)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {/* Create Report Bar */}
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Generate Structured Crop Health Report</CardTitle>
            <CardDescription>Creates a persisted report snapshot exportable as PDF or CSV</CardDescription>
          </CardHeader>
          <CardContent>
            {error && (
              <div className="mb-3 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700">{error}</div>
            )}
            <form onSubmit={handleGenerateReport} className="flex flex-col gap-3 sm:flex-row">
              <select
                className="rounded-lg border border-input bg-white px-3 py-2 text-sm sm:w-72"
                value={selectedFieldId}
                onChange={(e) => setSelectedFieldId(e.target.value)}
                required
              >
                {fields.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))}
              </select>
              <Input
                placeholder="Report title (e.g., Mid-Season Wheat Screening Brief)"
                value={reportTitle}
                onChange={(e) => setReportTitle(e.target.value)}
                required
                minLength={3}
                className="flex-1"
              />
              <Button type="submit" disabled={creating}>
                <Plus className="h-4 w-4" /> {creating ? "Generating..." : "Create Report"}
              </Button>
            </form>
          </CardContent>
        </Card>

        {/* Reports History Table */}
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Generated Reports &amp; Exports ({reports.length})</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-muted-foreground">
                    <th className="py-2 pr-3 font-medium">Title</th>
                    <th className="py-2 pr-3 font-medium">Field</th>
                    <th className="py-2 pr-3 font-medium">Status</th>
                    <th className="py-2 pr-3 font-medium">Mean NDVI</th>
                    <th className="py-2 pr-3 font-medium">Affected %</th>
                    <th className="py-2 text-right font-medium">Downloads</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {reports.map((rep) => (
                    <tr key={rep.id}>
                      <td className="py-3 pr-3 font-medium text-canopy-950">
                        {rep.title}
                        {rep.is_demo && (
                          <Badge variant="secondary" className="ml-2 text-[10px]">
                            Demo
                          </Badge>
                        )}
                      </td>
                      <td className="py-3 pr-3 text-muted-foreground">{rep.field_name}</td>
                      <td className="py-3 pr-3">
                        <Badge
                          variant={
                            rep.health_status.includes("High")
                              ? "destructive"
                              : rep.health_status.includes("Moderate")
                                ? "warning"
                                : "success"
                          }
                        >
                          {rep.health_status}
                        </Badge>
                      </td>
                      <td className="py-3 pr-3 font-mono">{formatNdvi(rep.ndvi_mean)}</td>
                      <td className="py-3 pr-3 font-mono">{rep.affected_pct.toFixed(2)}%</td>
                      <td className="py-3 text-right">
                        <div className="inline-flex gap-2">
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 text-[11px]"
                            onClick={async () => {
                              setError(null);
                              try {
                                await authenticatedDownload(
                                  `/api/reports/${rep.id}/pdf`,
                                  `crop_health_report_${rep.id.slice(0, 8)}.pdf`
                                );
                              } catch (err) {
                                setError(err instanceof ApiError ? err.detail : "Failed to download PDF.");
                              }
                            }}
                          >
                            <FileText className="h-3 w-3" /> PDF
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            className="h-7 text-[11px]"
                            onClick={async () => {
                              setError(null);
                              try {
                                await authenticatedDownload(
                                  `/api/reports/${rep.id}/csv`,
                                  `crop_health_report_${rep.id.slice(0, 8)}.csv`
                                );
                              } catch (err) {
                                setError(err instanceof ApiError ? err.detail : "Failed to download CSV.");
                              }
                            }}
                          >
                            <FileSpreadsheet className="h-3 w-3" /> CSV
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </div>
    </AppShell>
  );
}
