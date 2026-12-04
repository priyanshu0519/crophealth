"use client";

import React, { useEffect, useState } from "react";
import { resolveOverlayUrl } from "@/lib/api";

export function AuthenticatedImage({
  srcPath,
  alt,
  className = "w-full rounded-lg border border-border object-contain",
}: {
  srcPath: string | null;
  alt: string;
  className?: string;
}) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const url = resolveOverlayUrl(srcPath);
    if (!url) {
      setBlobUrl(null);
      return;
    }

    let revokedUrl: string | null = null;
    let active = true;
    setError(false);

    fetch(url, { credentials: "include" })
      .then((res) => {
        if (!res.ok) throw new Error("Failed to fetch overlay");
        return res.blob();
      })
      .then((blob) => {
        if (!active) return;
        revokedUrl = URL.createObjectURL(blob);
        setBlobUrl(revokedUrl);
      })
      .catch(() => {
        if (active) setError(true);
      });

    return () => {
      active = false;
      if (revokedUrl) URL.revokeObjectURL(revokedUrl);
    };
  }, [srcPath]);

  if (!srcPath || error) {
    return (
      <div className="flex h-48 items-center justify-center rounded-lg border border-dashed border-border bg-muted/40 text-xs text-muted-foreground">
        Overlay preview unavailable
      </div>
    );
  }

  if (!blobUrl) {
    return <div className="h-48 animate-pulse rounded-lg bg-muted" />;
  }

  return <img src={blobUrl} alt={alt} className={className} />;
}
