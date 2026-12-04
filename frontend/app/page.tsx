"use client";

import React from "react";
import Link from "next/link";
import { motion } from "framer-motion";
import {
  Activity,
  ArrowRight,
  BrainCircuit,
  Cpu,
  Database,
  FileBarChart2,
  Globe2,
  Layers,
  MapPin,
  Satellite,
  ServerCog,
  ShieldCheck,
  Users,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const CAPABILITIES = [
  {
    icon: Satellite,
    title: "Validated GeoTIFF Ingestion",
    desc: "Magic-byte verification, CRS preservation, NoData masking, and private object storage for multispectral scenes.",
  },
  {
    icon: Activity,
    title: "Band-Validated NDVI Engine",
    desc: "Computes (NIR - Red) / (NIR + Red) over tiled windows with explicit band checks and zero-denominator protection.",
  },
  {
    icon: BrainCircuit,
    title: "Modular U-Net Segmentation",
    desc: "PyTorch U-Net inference pipeline that segments potentially stressed crop regions and distinguishes exploratory mode.",
  },
  {
    icon: MapPin,
    title: "PostGIS Spatial Analytics",
    desc: "Geodesic and projected hectare calculations excluding clouds and NoData, rendered interactively in MapLibre.",
  },
  {
    icon: FileBarChart2,
    title: "Audit-Ready PDF & CSV Reports",
    desc: "One-click structured agronomic reports preserving CRS, acquisition date, model version, and screening disclaimers.",
  },
  {
    icon: ShieldCheck,
    title: "Defense-in-Depth Security",
    desc: "Argon2id passwords, HttpOnly JWT + CSRF cookies, RBAC, ownership checks, rate limits, and immutable audit logs.",
  },
];

const WORKFLOW_STEPS = [
  { step: "01", title: "Define Farm & Field AOI", text: "Register farm boundaries and agricultural plots with WGS84 GeoJSON polygons stored in PostGIS." },
  { step: "02", title: "Ingest Multispectral Imagery", text: "Upload GeoTIFF scenes validated for file signature, CRS, spectral bands, and raster limits." },
  { step: "03", title: "Compute NDVI & U-Net Mask", text: "Background workers run windowed NDVI calculations and U-Net stress segmentation." },
  { step: "04", title: "Inspect Map & Export Reports", text: "Explore overlays in MapLibre, review multi-date trends, and export PDF/CSV decision briefs." },
];

const TECH_STACK = [
  {
    icon: Globe2,
    layer: "Frontend & Interactive GIS",
    items: ["Next.js (App Router) & React", "TypeScript & Tailwind CSS + shadcn/ui", "MapLibre GL JS & Recharts", "Framer Motion state transitions"],
  },
  {
    icon: ServerCog,
    layer: "Backend & Geospatial Engine",
    items: ["Python FastAPI & Pydantic v2", "Rasterio, GeoPandas & Shapely", "NumPy, Pandas & OpenCV", "Tiled GeoTIFF & WGS84 geodesic math"],
  },
  {
    icon: Cpu,
    layer: "Deep Learning Segmentation",
    items: ["PyTorch CropStressUNet (256px)", "8-connected component filtering", "Spatial-split training & IoU/Dice eval", "Transparent exploratory fallback"],
  },
  {
    icon: Database,
    layer: "Spatial DB, Storage & Queue",
    items: ["PostgreSQL + PostGIS (SRID 4326)", "SQLAlchemy ORM & Alembic migrations", "MinIO / S3 private object storage", "Celery + Redis background workers"],
  },
];

const PROJECT_TEAM = [
  { name: "Priyanshu Harsh", roll: "2320717", role: "Data Processing, ML Pipeline & Integration" },
  { name: "Ayan Raj", roll: "2320705", role: "Satellite Data & Geospatial Preprocessing" },
  { name: "Sadhana Kumari", roll: "2320723", role: "NDVI & Crop-Health Analytics" },
  { name: "Sunil Kumar", roll: "2320727", role: "Dashboard, Visualization & Testing" },
];

export default function LandingPage() {
  const { user } = useAuth();

  return (
    <div className="min-h-screen bg-earth-50 text-canopy-950">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 border-b border-canopy-900/10 bg-earth-50/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-canopy-900 text-emerald-300">
              <Satellite className="h-5 w-5" />
            </div>
            <div>
              <span className="text-base font-bold tracking-tight text-canopy-950">CanopySight</span>
              <span className="ml-2 hidden rounded-full bg-canopy-100 px-2 py-0.5 text-[11px] font-medium text-canopy-800 sm:inline">
                B.Tech CSE-DS Capstone
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {user ? (
              <Button asChild>
                <Link href="/dashboard">
                  Open Dashboard <ArrowRight className="h-4 w-4" />
                </Link>
              </Button>
            ) : (
              <>
                <Button variant="ghost" asChild>
                  <Link href="/login">Sign In</Link>
                </Button>
                <Button asChild>
                  <Link href="/register">Create Account</Link>
                </Button>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="relative overflow-hidden bg-canopy-950 text-white">
        <div
          className="pointer-events-none absolute inset-0 opacity-20"
          style={{
            backgroundImage:
              "radial-gradient(circle at 20% 25%, #3C8E68 0%, transparent 45%), radial-gradient(circle at 80% 70%, #8C6D46 0%, transparent 40%)",
          }}
        />
        <div className="relative mx-auto grid max-w-7xl gap-10 px-4 py-16 sm:px-6 lg:grid-cols-12 lg:py-24">
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45 }}
            className="flex flex-col justify-center lg:col-span-7"
          >
            <div className="mb-4 inline-flex w-fit items-center gap-2 rounded-full border border-emerald-400/30 bg-canopy-900/80 px-3.5 py-1 text-xs font-medium text-emerald-200">
              <Layers className="h-3.5 w-3.5" />
              Geospatial Remote Sensing &amp; Deep Learning Decision Support
            </div>
            <h1 className="text-3xl font-bold leading-tight tracking-tight sm:text-5xl">
              Crop Health Monitoring &amp; Disease Region Segmentation from Satellite Imagery
            </h1>
            <p className="mt-5 max-w-2xl text-base leading-relaxed text-emerald-100/85 sm:text-lg">
              Monitor agricultural canopy vigor with band-validated NDVI analytics, highlight potentially stressed
              or affected crop zones using modular PyTorch U-Net segmentation, and inspect georeferenced outputs
              across time.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Button size="lg" className="bg-emerald-500 text-canopy-950 hover:bg-emerald-400" asChild>
                <Link href={user ? "/dashboard" : "/login"}>
                  {user ? "Launch Analytics Workspace" : "Sign In to Workspace"}
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </Button>
              <Button
                size="lg"
                variant="outline"
                className="border-emerald-300/30 bg-transparent text-white hover:bg-white/10"
                asChild
              >
                <Link href="/register">Register Analyst Account</Link>
              </Button>
            </div>
            <p className="mt-5 text-xs text-emerald-200/70">
              Scientific notice: Satellite vegetation stress indicators and AI segmentation masks support field
              scouting and do not replace laboratory pathogen diagnosis.
            </p>
          </motion.div>

          {/* Visual Telemetry Preview Card */}
          <motion.div
            initial={{ opacity: 0, scale: 0.98 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.5, delay: 0.1 }}
            className="lg:col-span-5"
          >
            <div className="rounded-2xl border border-white/15 bg-canopy-900/75 p-5 shadow-2xl backdrop-blur">
              <div className="mb-4 flex items-center justify-between border-b border-white/10 pb-3">
                <span className="text-xs font-semibold uppercase tracking-wider text-emerald-300">
                  Pipeline Architecture Snapshot
                </span>
                <span className="rounded bg-emerald-500/20 px-2 py-0.5 font-mono text-[11px] text-emerald-200">
                  EPSG:4326 / PostGIS
                </span>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-xl border border-white/10 bg-canopy-950/70 p-3.5">
                  <p className="text-[11px] text-emerald-200/70">Spectral Formula</p>
                  <p className="mt-1 font-mono text-sm font-semibold text-white">(NIR - Red) / (NIR + Red)</p>
                </div>
                <div className="rounded-xl border border-white/10 bg-canopy-950/70 p-3.5">
                  <p className="text-[11px] text-emerald-200/70">Segmentation Core</p>
                  <p className="mt-1 font-mono text-sm font-semibold text-white">PyTorch U-Net 256px</p>
                </div>
                <div className="rounded-xl border border-white/10 bg-canopy-950/70 p-3.5">
                  <p className="text-[11px] text-emerald-200/70">Raster Engine</p>
                  <p className="mt-1 font-mono text-sm font-semibold text-white">Rasterio + GeoPandas</p>
                </div>
                <div className="rounded-xl border border-white/10 bg-canopy-950/70 p-3.5">
                  <p className="text-[11px] text-emerald-200/70">Storage &amp; Queue</p>
                  <p className="mt-1 font-mono text-sm font-semibold text-white">MinIO S3 + Celery</p>
                </div>
              </div>
              <div className="mt-4 rounded-xl border border-emerald-400/20 bg-emerald-950/50 p-3.5 text-xs text-emerald-100/85">
                <div className="flex items-center gap-2 font-semibold text-emerald-300">
                  <Database className="h-4 w-4" />
                  Dual Acquisition &amp; Private Workspace
                </div>
                <p className="mt-1">
                  Discover and retrieve Sentinel-2 L2A bands automatically via Copernicus STAC or upload your own
                  GeoTIFFs into a private PostGIS workspace with revocable collaboration controls.
                </p>
              </div>
            </div>
          </motion.div>
        </div>
      </section>

      {/* Capabilities */}
      <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6">
        <div className="mb-10 max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-widest text-canopy-700">Platform Capabilities</p>
          <h2 className="mt-2 text-2xl font-bold tracking-tight sm:text-3xl">
            End-to-End Geospatial Crop Intelligence
          </h2>
        </div>
        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
          {CAPABILITIES.map((cap) => {
            const Icon = cap.icon;
            return (
              <Card key={cap.title} className="border-canopy-900/10 bg-white">
                <CardHeader>
                  <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-lg bg-canopy-100 text-canopy-800">
                    <Icon className="h-5 w-5" />
                  </div>
                  <CardTitle>{cap.title}</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-sm leading-relaxed text-muted-foreground">{cap.desc}</p>
                </CardContent>
              </Card>
            );
          })}
        </div>
      </section>

      {/* How It Works */}
      <section className="border-t border-border bg-white py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="mb-10">
            <p className="text-xs font-semibold uppercase tracking-widest text-canopy-700">Methodology</p>
            <h2 className="mt-2 text-2xl font-bold tracking-tight sm:text-3xl">How the System Works</h2>
          </div>
          <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-4">
            {WORKFLOW_STEPS.map((item) => (
              <div key={item.step} className="rounded-xl border border-border bg-earth-50 p-5">
                <span className="font-mono text-xs font-bold text-canopy-700">STEP {item.step}</span>
                <h3 className="mt-2 text-base font-semibold text-canopy-950">{item.title}</h3>
                <p className="mt-2 text-sm text-muted-foreground">{item.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Technology Overview */}
      <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6">
        <div className="mb-10 max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-widest text-canopy-700">Technology Overview</p>
          <h2 className="mt-2 text-2xl font-bold tracking-tight sm:text-3xl">
            Modular Geospatial &amp; Deep-Learning Architecture
          </h2>
        </div>
        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-4">
          {TECH_STACK.map((group) => {
            const Icon = group.icon;
            return (
              <Card key={group.layer} className="border-canopy-900/10 bg-white">
                <CardHeader className="pb-3">
                  <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-lg bg-canopy-100 text-canopy-800">
                    <Icon className="h-4 w-4" />
                  </div>
                  <CardTitle className="text-base">{group.layer}</CardTitle>
                </CardHeader>
                <CardContent>
                  <ul className="space-y-1.5 text-xs text-muted-foreground">
                    {group.items.map((item) => (
                      <li key={item} className="flex items-start gap-2">
                        <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-canopy-600" />
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </CardContent>
              </Card>
            );
          })}
        </div>
      </section>

      {/* Academic Context & Research Team */}
      <section className="border-t border-border bg-white py-14">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="mb-8 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
            <div>
              <p className="text-xs font-semibold uppercase tracking-widest text-canopy-700">Academic Context</p>
              <h2 className="mt-1.5 text-xl font-bold tracking-tight sm:text-2xl">
                B.Tech CSE – Data Science Final-Year Project
              </h2>
            </div>
            <div className="inline-flex items-center gap-2 rounded-lg border border-canopy-900/15 bg-canopy-50 px-3.5 py-2 text-xs text-canopy-900">
              <Users className="h-4 w-4 text-canopy-700" />
              <span>
                Project Guide: <strong>Dr. Honey Sharma</strong>
              </span>
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {PROJECT_TEAM.map((member) => (
              <div key={member.roll} className="rounded-xl border border-border bg-earth-50 p-4">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-canopy-950">{member.name}</p>
                  <span className="rounded bg-canopy-100 px-2 py-0.5 font-mono text-[11px] font-medium text-canopy-800">
                    {member.roll}
                  </span>
                </div>
                <p className="mt-1.5 text-xs text-muted-foreground">{member.role}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-border bg-canopy-950 py-8 text-xs text-emerald-100/70">
        <div className="mx-auto flex max-w-7xl flex-col justify-between gap-4 px-4 sm:flex-row sm:items-center sm:px-6">
          <p>CanopySight — Crop Health Monitoring and Disease Region Segmentation from Satellite Imagery</p>
          <p>Next.js • TypeScript • MapLibre GL • FastAPI • PostGIS • PyTorch U-Net • Rasterio</p>
        </div>
      </footer>
    </div>
  );
}
