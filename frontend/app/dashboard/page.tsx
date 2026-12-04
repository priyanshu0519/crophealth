"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Clock,
  LandPlot,
  Leaf,
  Map as MapIcon,
  UploadCloud,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { NDVITrendChart } from "@/components/charts/AnalyticsCharts";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { apiRequest, ApiError } from "@/lib/api";
import { formatArea, formatNdvi } from "@/lib/utils";
import type { DashboardSummary } from "@/types/api";

export default function DashboardPage() {
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiRequest<DashboardSummary>("/analytics/dashboard")
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load dashboard."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <AppShell
      title="Crop Health Overview"
      subtitle="Aggregated telemetry across monitored farms, fields, NDVI analyses, and U-Net jobs"
    >
      {loading ? (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-5">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="h-28 animate-pulse rounded-xl bg-white shadow-sm" />
          ))}
        </div>
      ) : error || !data ? (
        <Card className="border-red-200 bg-red-50">
          <CardContent className="p-6 text-sm text-red-700">{error || "No dashboard data available."}</CardContent>
        </Card>
      ) : (
        <div className="space-y-6">
          {data.total_farms === 0 && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-canopy-700/20 bg-canopy-50 px-4 py-3 text-xs text-canopy-950">
              <div className="space-y-0.5">
                <p className="font-semibold">Welcome to your private CropSight workspace</p>
                <p className="text-muted-foreground">
                  No farms or demo records are mixed into your account. Register a farm &amp; field boundary, then
                  auto-retrieve Sentinel-2 imagery or upload a GeoTIFF.
                </p>
              </div>
              <div className="flex gap-2">
                <Button size="sm" asChild>
                  <Link href="/farms">
                    <LandPlot className="h-3.5 w-3.5" /> Create Farm &amp; Field
                  </Link>
                </Button>
                <Button size="sm" variant="outline" asChild>
                  <Link href="/upload">
                    <UploadCloud className="h-3.5 w-3.5" /> Acquire Imagery
                  </Link>
                </Button>
              </div>
            </div>
          )}

          {data.includes_demo_data && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                <span>
                  <strong>Demo Study Data Included:</strong> Metrics currently incorporate seeded synthetic
                  Sentinel-2 observations labeled <span className="font-mono">[Demo]</span> alongside any uploaded
                  imagery. Screening indicators require field verification.
                </span>
              </div>
              <div className="flex gap-2">
                <Button size="sm" variant="outline" asChild>
                  <Link href="/upload">
                    <UploadCloud className="h-3.5 w-3.5" /> Upload GeoTIFF
                  </Link>
                </Button>
                <Button size="sm" asChild>
                  <Link href="/map">
                    <MapIcon className="h-3.5 w-3.5" /> Open Map
                  </Link>
                </Button>
              </div>
            </div>
          )}

          {/* KPI Cards */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center justify-between text-xs">
                  <span>Monitored Farms</span>
                  <LandPlot className="h-4 w-4 text-canopy-700" />
                </CardDescription>
                <CardTitle className="text-2xl font-bold">{data.total_farms}</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">{data.total_fields} agricultural fields</CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center justify-between text-xs">
                  <span>Monitored Area</span>
                  <MapIcon className="h-4 w-4 text-canopy-700" />
                </CardDescription>
                <CardTitle className="text-2xl font-bold">{formatArea(data.total_monitored_area_ha)}</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">WGS84 geodesic hectares</CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center justify-between text-xs">
                  <span>Healthy Crop Area</span>
                  <Leaf className="h-4 w-4 text-emerald-600" />
                </CardDescription>
                <CardTitle className="text-2xl font-bold text-emerald-700">
                  {formatArea(data.healthy_crop_area_ha)}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">Latest valid-pixel classification</CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center justify-between text-xs">
                  <span>Candidate Stressed Area</span>
                  <AlertTriangle className="h-4 w-4 text-orange-600" />
                </CardDescription>
                <CardTitle className="text-2xl font-bold text-orange-700">
                  {formatArea(data.stressed_crop_area_ha)}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">Requires field scouting</CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center justify-between text-xs">
                  <span>Average NDVI</span>
                  <Activity className="h-4 w-4 text-canopy-700" />
                </CardDescription>
                <CardTitle className="text-2xl font-bold">{formatNdvi(data.average_ndvi)}</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">(NIR - Red) / (NIR + Red)</CardContent>
            </Card>
          </div>

          {/* Charts & Recent Jobs */}
          <div className="grid gap-6 lg:grid-cols-12">
            <Card className="lg:col-span-7">
              <CardHeader className="flex flex-row items-center justify-between">
                <div>
                  <CardTitle>Crop Health &amp; NDVI Trajectory</CardTitle>
                  <CardDescription>Mean NDVI across acquisition dates from backend analyses</CardDescription>
                </div>
                <Button variant="outline" size="sm" asChild>
                  <Link href="/ndvi">
                    Inspect NDVI <ArrowUpRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
              </CardHeader>
              <CardContent>
                <NDVITrendChart data={data.ndvi_trend} />
              </CardContent>
            </Card>

            <Card className="lg:col-span-5">
              <CardHeader>
                <CardTitle>Recent Processing Jobs</CardTitle>
                <CardDescription>Background raster validation, NDVI, and U-Net inference</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {data.recent_jobs.length === 0 ? (
                  <p className="py-8 text-center text-sm text-muted-foreground">No jobs submitted yet.</p>
                ) : (
                  data.recent_jobs.map((job) => (
                    <div key={job.id} className="rounded-lg border border-border p-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-semibold text-canopy-950">{job.field_name || job.field_id}</span>
                        <Badge
                          variant={
                            job.status === "completed"
                              ? "success"
                              : job.status === "failed"
                                ? "destructive"
                                : "warning"
                          }
                        >
                          {job.status}
                        </Badge>
                      </div>
                      <p className="mt-1 text-muted-foreground">{job.current_stage}</p>
                      <Progress value={job.progress_pct} className="mt-2 h-1.5" />
                    </div>
                  ))
                )}
              </CardContent>
            </Card>
          </div>

          {/* Recent Analyses & Notifications */}
          <div className="grid gap-6 lg:grid-cols-12">
            <Card className="lg:col-span-8">
              <CardHeader className="flex flex-row items-center justify-between">
                <div>
                  <CardTitle>Recent Satellite NDVI Analyses</CardTitle>
                  <CardDescription>Verified raster statistics computed per field observation</CardDescription>
                </div>
                <Button variant="outline" size="sm" asChild>
                  <Link href="/analytics">View Reports</Link>
                </Button>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="py-2 pr-3 font-medium">Field</th>
                        <th className="py-2 pr-3 font-medium">Acq. Date</th>
                        <th className="py-2 pr-3 font-medium">Mean NDVI</th>
                        <th className="py-2 pr-3 font-medium">Healthy</th>
                        <th className="py-2 pr-3 font-medium">Stressed</th>
                        <th className="py-2 font-medium">Valid %</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {data.recent_analyses.map((item) => (
                        <tr key={item.id}>
                          <td className="py-2.5 pr-3 font-medium text-canopy-950">
                            {item.field_name}
                            {item.is_demo && (
                              <Badge variant="secondary" className="ml-2 text-[10px]">
                                Demo
                              </Badge>
                            )}
                          </td>
                          <td className="py-2.5 pr-3 font-mono">{item.acquisition_date || "—"}</td>
                          <td className="py-2.5 pr-3 font-mono font-semibold">
                            {item.is_available ? formatNdvi(item.mean_ndvi) : "Unavailable"}
                          </td>
                          <td className="py-2.5 pr-3 text-emerald-700">{formatArea(item.healthy_area_ha)}</td>
                          <td className="py-2.5 pr-3 text-orange-700">
                            {formatArea(item.moderate_stress_area_ha + item.severe_stress_area_ha)}
                          </td>
                          <td className="py-2.5 font-mono">{item.valid_pixel_pct.toFixed(1)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>

            <Card className="lg:col-span-4">
              <CardHeader>
                <CardTitle>Alerts &amp; Notifications</CardTitle>
                <CardDescription>Pipeline updates and stress watch events</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2.5">
                {data.notifications.length === 0 ? (
                  <div className="flex flex-col items-center justify-center py-8 text-center text-xs text-muted-foreground">
                    <CheckCircle2 className="mb-2 h-6 w-6 text-canopy-600" />
                    <p>No unread alerts. Submit an analysis job to receive notifications.</p>
                  </div>
                ) : (
                  data.notifications.map((n) => (
                    <div key={n.id} className="rounded-lg border border-border bg-canopy-50/60 p-3 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-canopy-950">{n.title}</span>
                        <Clock className="h-3 w-3 text-muted-foreground" />
                      </div>
                      <p className="mt-1 text-muted-foreground">{n.message}</p>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </AppShell>
  );
}
