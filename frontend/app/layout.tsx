import type { Metadata } from "next";
import { AuthProvider } from "@/lib/auth-context";
import "./globals.css";

export const metadata: Metadata = {
  title: "CanopySight | Crop Health Monitoring & Disease Region Segmentation",
  description:
    "Geospatial agricultural intelligence platform for multispectral NDVI analysis, U-Net stress segmentation, and field monitoring.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen font-sans antialiased">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
