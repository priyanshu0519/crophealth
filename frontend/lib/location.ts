import type maplibregl from "maplibre-gl";
import { apiRequest, ApiError } from "@/lib/api";
import type { LocationDetectResponse } from "@/types/api";

export interface LocateUserCallbacks {
  onSuccess?: (result: LocationDetectResponse) => void;
  onError?: (message: string) => void;
}

export async function locateUser(
  map: maplibregl.Map | null,
  callbacks: LocateUserCallbacks = {}
): Promise<LocationDetectResponse | null> {
  if (typeof navigator === "undefined" || !navigator.geolocation) {
    const msg = "Geolocation is not supported by this browser.";
    if (callbacks.onError) {
      callbacks.onError(msg);
    } else if (typeof window !== "undefined") {
      window.alert(msg);
    }
    return null;
  }

  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      async (position) => {
        const latitude = position.coords.latitude;
        const longitude = position.coords.longitude;
        const accuracy = position.coords.accuracy;

        if (map) {
          map.flyTo({
            center: [longitude, latitude],
            zoom: 16,
            essential: true,
          });
        }

        try {
          const data = await apiRequest<LocationDetectResponse>("/location/detect", {
            method: "POST",
            body: JSON.stringify({
              latitude,
              longitude,
              accuracy,
            }),
          });
          callbacks.onSuccess?.(data);
          resolve(data);
        } catch (err) {
          const msg =
            err instanceof ApiError
              ? err.detail
              : err instanceof Error
              ? err.message
              : "Location processing failed";
          callbacks.onError?.(msg);
          resolve(null);
        }
      },
      (error) => {
        const msg = `Unable to detect location: ${error.message}`;
        if (callbacks.onError) {
          callbacks.onError(msg);
        } else if (typeof window !== "undefined") {
          window.alert(msg);
        }
        resolve(null);
      },
      {
        enableHighAccuracy: true,
        timeout: 15000,
        maximumAge: 0,
      }
    );
  });
}
