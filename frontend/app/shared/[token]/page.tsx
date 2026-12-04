"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { AlertTriangle, Leaf, MapPin, Satellite, ShieldCheck } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { formatArea, formatNdvi } from "@/lib/utils";
import type { PublicSharedView } from "@/types/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export default function PublicSharedReportPage() {
  const params = useParams<{ token: string }>();
  const token = params?.token;
  const [data, setData] = useState<PublicSharedView | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    apiRequest<PublicSharedView>(`/public/shared/${encodeURIComponent(token)}`, {}, false)
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Shared link unavailable."))
      .finally(() => setLoading(false));
  }, [token]);

  return (
    <div className="min-h-screen bg-earth-50 text-canopy-950">
      <header className="border-b border-border bg-white px-4 py-4 sm:px-6">
        <div className="mx-auto flex max-w-5xl items-center justify-between">
          <Link href="/" className="flex items-center gap-2">
            <Satellite className="h-5 w-5 text-canopy-700" />
            <span className="font-bold">CanopySight</span>
            <Badge variant="secondary">Public Read-Only Share</Badge>
          </Link>
          <Button size="sm" variant="outline" asChild>
            <Link href="/login">Sign In</Link>
          </Button>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-8 sm:px-6">
        {loading ? (
          <div className="h-64 animate-pulse rounded-xl bg-white" />
        ) : error || !data ? (
          <Card className="border-red-200 bg-red-50">
            <CardContent className="p-6 text-sm text-red-700">{error || "Shared summary not found."}</CardContent>
          </Card>
        ) : (
          <>
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <CardTitle className="text-xl">{data.farm_name}</CardTitle>
                    <CardDescription className="flex items-center gap-1.5 pt-1">
                      <MapPin className="h-3.5 w-3.5" />
                      {data.region}, {data.country} • {formatArea(data.total_area_ha)}
                    </CardDescription>
                  </div>
                  {data.label && <Badge variant="success">{data.label}</Badge>}
                </div>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
                  <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{data.disclaimer}</span>
                </div>
              </CardContent>
            </Card>

            <div className="grid gap-4 md:grid-cols-2">
              {data.fields.map((fld, idx) => (
                <Card key={idx}>
                  <CardHeader className="pb-2">
                    <div className="flex items-center justify-between">
                      <CardTitle className="text-sm">{fld.name}</CardTitle>
                      <Badge variant="secondary">{fld.crop_type}</Badge>
                    </div>
                    <CardDescription className="text-xs">
                      {formatArea(fld.area_ha)}
                      {fld.planting_date ? ` • Sown: ${fld.planting_date}` : ""}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="grid grid-cols-3 gap-2 text-xs">
                    <div className="rounded-lg bg-canopy-50 p-2.5">
                      <p className="text-muted-foreground">Latest NDVI</p>
                      <p className="mt-1 font-mono font-semibold">{formatNdvi(fld.latest_ndvi)}</p>
                    </div>
                    <div className="rounded-lg bg-emerald-50 p-2.5">
                      <p className="text-muted-foreground">Healthy</p>
                      <p className="mt-1 font-mono font-semibold text-emerald-700">
                        {formatArea(fld.healthy_area_ha)}
                      </p>
                    </div>
                    <div className="rounded-lg bg-orange-50 p-2.5">
                      <p className="text-muted-foreground">Candidate Stress</p>
                      <p className="mt-1 font-mono font-semibold text-orange-700">
                        {fld.affected_pct !== null ? `${fld.affected_pct.toFixed(1)}%` : "—"}
                      </p>
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>

            {data.reports.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <Leaf className="h-4 w-4 text-canopy-700" />
                    Shared Screening Reports
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {data.reports.map((rep, idx) => (
                    <div key={idx} className="rounded-lg border border-border bg-white p-4 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-canopy-950">{rep.title}</span>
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
                      </div>
                      <p className="mt-1 text-muted-foreground">{rep.summary_text}</p>
                      <p className="mt-2 font-mono text-[11px] text-muted-foreground">
                        Field: {rep.field_name} • Mean NDVI: {formatNdvi(rep.ndvi_mean)} • Affected:{" "}
                        {rep.affected_pct.toFixed(2)}%
                      </p>
                    </div>
                  ))}
                </CardContent>
              </Card>
            )}

            <p className="flex items-center justify-center gap-1.5 text-center text-[11px] text-muted-foreground">
              <AlertTriangle className="h-3.5 w-3.5" />
              Private owner account details are intentionally omitted from public read-only share links.
            </p>
          </>
        )}
      </main>
    </div>
  );
}
