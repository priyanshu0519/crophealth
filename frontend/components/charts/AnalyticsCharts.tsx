"use client";

import React, { useEffect, useRef } from "react";
import * as echarts from "echarts";
import type { NDVIHistogramBin } from "@/types/api";

function EChartCanvas({
  option,
  heightClass = "h-72",
}: {
  option: echarts.EChartsOption;
  heightClass?: string;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const initialOptionRef = useRef(option);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const instance = echarts.init(el);
    chartRef.current = instance;
    instance.setOption(initialOptionRef.current);

    const observer = new ResizeObserver(() => {
      instance.resize();
    });
    observer.observe(el);

    return () => {
      observer.disconnect();
      instance.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    chartRef.current?.setOption(option, { notMerge: true });
  }, [option]);

  return <div ref={containerRef} className={`w-full ${heightClass}`} />;
}

export function NDVITrendChart({
  data,
}: {
  data: Array<{
    date: string;
    field_name: string;
    mean_ndvi: number | null;
    healthy_area_ha: number;
    stressed_area_ha: number;
  }>;
}) {
  if (!data.length) {
    return (
      <p className="py-10 text-center text-sm text-muted-foreground">
        No multi-date NDVI records available yet.
      </p>
    );
  }

  const dates = data.map((d) => d.date);
  const values = data.map((d) => d.mean_ndvi);

  const option: echarts.EChartsOption = {
    tooltip: {
      trigger: "axis",
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const first = list[0] as { dataIndex?: number } | undefined;
        const idx = first?.dataIndex ?? 0;
        const row = data[idx];
        if (!row) return "";
        return [
          `<strong>${row.field_name}</strong>`,
          `Date: ${row.date}`,
          `Mean NDVI: <b>${row.mean_ndvi !== null ? row.mean_ndvi.toFixed(3) : "N/A"}</b>`,
          `Healthy: ${row.healthy_area_ha.toFixed(2)} ha | Stressed: ${row.stressed_area_ha.toFixed(2)} ha`,
        ].join("<br/>");
      },
    },
    grid: { top: 24, right: 20, bottom: 32, left: 46 },
    xAxis: {
      type: "category",
      data: dates,
      axisLabel: { fontSize: 11, color: "#475569" },
    },
    yAxis: {
      type: "value",
      min: -0.2,
      max: 1.0,
      axisLabel: { fontSize: 11, color: "#475569" },
      splitLine: { lineStyle: { type: "dashed", color: "#E2E8F0" } },
    },
    series: [
      {
        name: "Mean NDVI",
        type: "line",
        smooth: true,
        symbolSize: 7,
        data: values,
        lineStyle: { color: "#194331", width: 2.5 },
        itemStyle: { color: "#2B7253" },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: "rgba(43, 114, 83, 0.35)" },
            { offset: 1, color: "rgba(43, 114, 83, 0.02)" },
          ]),
        },
      },
    ],
  };

  return <EChartCanvas option={option} heightClass="h-72" />;
}

export function NDVIHistogramChart({ bins }: { bins: NDVIHistogramBin[] }) {
  if (!bins.length) {
    return (
      <p className="py-10 text-center text-sm text-muted-foreground">
        No histogram bins available.
      </p>
    );
  }

  const option: echarts.EChartsOption = {
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params];
        const item = list[0] as { dataIndex?: number } | undefined;
        const bin = bins[item?.dataIndex ?? 0];
        if (!bin) return "";
        return `NDVI ${bin.range}<br/>Pixel Share: <b>${bin.pct}%</b> (${bin.count} px)`;
      },
    },
    grid: { top: 20, right: 16, bottom: 42, left: 46 },
    xAxis: {
      type: "category",
      name: "NDVI Bin Midpoint",
      nameLocation: "middle",
      nameGap: 26,
      nameTextStyle: { fontSize: 11, color: "#64748B" },
      data: bins.map((b) => String(b.midpoint)),
      axisLabel: { fontSize: 11, color: "#475569" },
    },
    yAxis: {
      type: "value",
      axisLabel: { fontSize: 11, color: "#475569", formatter: "{value}%" },
      splitLine: { lineStyle: { type: "dashed", color: "#E2E8F0" } },
    },
    series: [
      {
        type: "bar",
        barMaxWidth: 36,
        data: bins.map((entry) => ({
          value: entry.pct,
          itemStyle: {
            borderRadius: [4, 4, 0, 0],
            color: entry.midpoint < 0.25 ? "#DC2626" : entry.midpoint < 0.5 ? "#D97706" : "#15803D",
          },
        })),
      },
    ],
  };

  return <EChartCanvas option={option} heightClass="h-64" />;
}

export function AreaBreakdownChart({
  data,
}: {
  data: Array<{ name: string; healthy_area_ha: number; stressed_area_ha: number }>;
}) {
  if (!data.length) {
    return (
      <p className="py-10 text-center text-sm text-muted-foreground">
        No area statistics available.
      </p>
    );
  }

  const option: echarts.EChartsOption = {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    legend: { top: 0, textStyle: { fontSize: 11, color: "#334155" } },
    grid: { top: 34, right: 16, bottom: 36, left: 52 },
    xAxis: {
      type: "category",
      data: data.map((d) => d.name),
      axisLabel: { fontSize: 11, color: "#475569" },
    },
    yAxis: {
      type: "value",
      axisLabel: { fontSize: 11, color: "#475569", formatter: "{value} ha" },
      splitLine: { lineStyle: { type: "dashed", color: "#E2E8F0" } },
    },
    series: [
      {
        name: "Healthy (ha)",
        type: "bar",
        stack: "area",
        barMaxWidth: 42,
        data: data.map((d) => d.healthy_area_ha),
        itemStyle: { color: "#2B7253" },
      },
      {
        name: "Candidate Stress (ha)",
        type: "bar",
        stack: "area",
        barMaxWidth: 42,
        data: data.map((d) => d.stressed_area_ha),
        itemStyle: { color: "#EA580C", borderRadius: [4, 4, 0, 0] },
      },
    ],
  };

  return <EChartCanvas option={option} heightClass="h-72" />;
}
