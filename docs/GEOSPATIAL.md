# Geospatial and raster processing

## Input data

The upload pipeline expects georeferenced raster data, normally GeoTIFF. The backend validates file size, raster dimensions, band count, metadata, CRS/geotransform, and supported format before storing source objects and metadata.

Supported input paths include a multispectral GeoTIFF and separate Red/NIR GeoTIFFs with optional Green, Blue, and scene-classification inputs. Separate bands are stacked onto a common aligned grid by the upload workflow.

A rendered RGB image is not a substitute for multispectral reflectance data. It generally does not contain a recoverable near-infrared channel.

## Band mapping and NDVI

NDVI is calculated as `(NIR - Red) / (NIR + Red)`. For Sentinel-2, common band choices are B04 (Red) and B08 (NIR). The API uses 1-based raster band indices. Red and NIR must both be supplied, be distinct, and be within the raster band count. Automatic mapping is used only where supported metadata/heuristics allow it.

The computation excludes non-finite pixels, NoData values, and pixels where the absolute denominator is near zero. Outputs include mean/min/max/std NDVI, valid pixel percentage, class area estimates, a 10-bin histogram, and a transparent RGBA overlay.

Current NDVI area classes:
- Healthy: NDVI >= 0.50
- Moderate stress: 0.25 <= NDVI < 0.50
- Severe stress: NDVI < 0.25

These are screening thresholds, not universal agronomic disease thresholds. Interpret them in crop, season, sensor, soil, illumination, and field context.

## Area estimates

Area estimates use CRS, pixel scale, and a representative latitude for geographic-coordinate data. Verify CRS, geotransform, pixel size, and footprint before relying on hectare values.

## Segmentation

Segmentation can use trained PyTorch weights or an exploratory fallback when a trained checkpoint is unavailable. The result includes inference/runtime metadata and a disclaimer. The configured mask classes are:
- 0: healthy/normal canopy
- 1: potentially stressed/affected crop zone
- 255: excluded NoData

The output mask is post-processed to remove small isolated connected components. Candidate affected polygons are derived from the mask. Check inference mode, checkpoint metadata, evaluation metadata, and limitations before interpretation.

## Raster tiles and map display

The backend creates 256 × 256 PNG tiles in EPSG:3857. The frontend requests XYZ URLs using `{z}/{x}/{y}`. The backend accepts `scheme=xyz` (default) or `scheme=tms`; TMS rows are converted to canonical XYZ before rendering.

Rasterio/GDAL `WarpedVRT` performs reprojection/resampling when available. A NumPy sampling fallback is retained for lightweight test environments. Composite imagery uses a per-band 2nd–98th percentile stretch; NDVI and segmentation tiles use dedicated renderers. Transparent empty tiles are expected outside raster bounds or where no valid data exists.

## Map troubleshooting

1. Select the correct field and observation date.
2. Confirm an imagery record exists and processing completed.
3. Confirm the NDVI/segmentation result is available and includes tile URL/bounds.
4. Inspect tile requests in browser DevTools; check status code, URL, and `X-Tile-Status`.
5. If `X-Tile-Status=empty`, inspect raster bounds, CRS, geotransform, and tile intersection.
6. If a basemap alone displays a coverage notice, switch Satellite/OSM/Light; basemaps are external services.
7. For 401/403 verify session and field permissions; for 404 verify result/object storage; for 500 inspect backend/worker logs.
