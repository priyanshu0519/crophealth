"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export function Progress({ value = 0, className }: { value?: number; className?: string }) {
  const clamped = Math.max(0, Math.min(100, value));
  return (
    <div className={cn("relative h-2.5 w-full overflow-hidden rounded-full bg-canopy-100", className)}>
      <div
        className="h-full bg-canopy-700 transition-all duration-300"
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
}
