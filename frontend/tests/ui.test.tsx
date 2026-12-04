import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { formatArea, formatBytes, formatNdvi } from "@/lib/utils";
import { AuthProvider } from "@/lib/auth-context";
import { locateUser } from "@/lib/location";
import { resolveApiUrl } from "@/lib/api";
import LandingPage from "@/app/page";

describe("Utility formatters", () => {
  it("formats area, NDVI, and file sizes accurately", () => {
    expect(formatArea(12.3456)).toBe("12.35 ha");
    expect(formatArea(null)).toBe("—");
    expect(formatNdvi(0.6789)).toBe("0.679");
    expect(formatBytes(2048)).toBe("2.0 KB");
  });
});

describe("Landing page component", () => {
  it("renders title, workflow steps, and scientific disclaimer", () => {
    render(
      <AuthProvider>
        <LandingPage />
      </AuthProvider>
    );
    expect(
      screen.getByText(/Crop Health Monitoring & Disease Region Segmentation from Satellite Imagery/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/How the System Works/i)).toBeInTheDocument();
    expect(screen.getByText(/Technology Overview/i)).toBeInTheDocument();
    expect(screen.getByText(/Academic Context/i)).toBeInTheDocument();
    expect(screen.getByText(/Dr\. Honey Sharma/i)).toBeInTheDocument();
    expect(screen.getByText(/do not replace laboratory pathogen diagnosis/i)).toBeInTheDocument();
  });
});

describe("Geolocation helper", () => {
  it("flies MapLibre map and posts coordinates to /location/detect", async () => {
    const flyTo = vi.fn();
    const fakeMap = { flyTo } as unknown as Parameters<typeof locateUser>[0];

    const originalGeo = navigator.geolocation;
    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: {
        getCurrentPosition: (success: PositionCallback) => {
          success({
            coords: {
              latitude: 30.89,
              longitude: 75.81,
              accuracy: 10,
              altitude: null,
              altitudeAccuracy: null,
              heading: null,
              speed: null,
              toJSON: () => ({}),
            },
            timestamp: Date.now(),
            toJSON: () => ({}),
          } as GeolocationPosition);
        },
      },
    });

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          latitude: 30.89,
          longitude: 75.81,
          accuracy_m: 10,
          point_geojson: { type: "Point", coordinates: [75.81, 30.89] },
          containing_fields: [],
          nearest_field: null,
          nearby_fields: [],
          reverse_geocode: null,
          detected_at: new Date().toISOString(),
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const onSuccess = vi.fn();
    const result = await locateUser(fakeMap, { onSuccess });
    expect(flyTo).toHaveBeenCalledWith({ center: [75.81, 30.89], zoom: 16, essential: true });
    expect(fetchSpy).toHaveBeenCalled();
    expect(result?.latitude).toBe(30.89);
    expect(onSuccess).toHaveBeenCalledTimes(1);

    fetchSpy.mockRestore();
    Object.defineProperty(navigator, "geolocation", { configurable: true, value: originalGeo });
  });

  it("resolves browser routes relatively via /api and uses BACKEND_URL on server runtimes", () => {
    expect(resolveApiUrl("/farms")).toBe("/api/farms");
    const origWindow = globalThis.window;
    const origBackendUrl = process.env.BACKEND_URL;
    try {
      // Simulate server function runtime with Vercel service binding injected
      // @ts-expect-error testing server branch without window
      delete globalThis.window;
      process.env.BACKEND_URL = "https://backend-internal.vercel.run";
      expect(resolveApiUrl("/farms")).toBe("https://backend-internal.vercel.run/api/farms");
    } finally {
      globalThis.window = origWindow;
      if (origBackendUrl === undefined) {
        delete process.env.BACKEND_URL;
      } else {
        process.env.BACKEND_URL = origBackendUrl;
      }
    }
  });
});
