import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { formatArea, formatBytes, formatNdvi } from "@/lib/utils";
import { AuthProvider } from "@/lib/auth-context";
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
