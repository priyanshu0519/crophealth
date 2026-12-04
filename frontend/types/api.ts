export interface GeoJsonPolygon {
  type: "Polygon" | "MultiPolygon";
  coordinates: number[][][] | number[][][][];
}

export interface UserPublic {
  id: string;
  email: string;
  full_name: string;
  organization: string | null;
  role_name: "admin" | "analyst" | "viewer" | string;
  permissions: string[];
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface AuthSessionResponse {
  user: UserPublic;
  csrf_token: string;
  access_token?: string | null;
  token_type: string;
}

export interface Farm {
  id: string;
  owner_id: string;
  name: string;
  region: string;
  country: string;
  description: string | null;
  boundary: GeoJsonPolygon | null;
  total_area_ha: number;
  field_count: number;
  access_role?: "viewer" | "analyst" | "editor" | "owner" | string;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export interface AgriculturalField {
  id: string;
  farm_id: string;
  farm_name: string | null;
  name: string;
  crop_type: string;
  planting_date: string | null;
  boundary: GeoJsonPolygon;
  area_ha: number;
  crs_epsg: number;
  notes: string | null;
  is_demo: boolean;
  latest_ndvi: number | null;
  latest_affected_pct: number | null;
  created_at: string;
  updated_at: string;
}

export interface SatelliteImage {
  id: string;
  field_id: string;
  field_name: string | null;
  uploaded_by_id: string | null;
  original_filename: string;
  file_size_bytes: number;
  sha256_checksum: string;
  mime_type: string;
  source_sensor: string;
  acquisition_mode?: string;
  stac_collection?: string | null;
  stac_item_id?: string | null;
  source_assets_json?: Record<string, unknown>;
  acquisition_date: string;
  crs_epsg: number | null;
  width_px: number;
  height_px: number;
  band_count: number;
  band_mapping_json: Record<string, number>;
  nodata_value: number | null;
  cloud_cover_pct: number | null;
  bounds_geojson: GeoJsonPolygon | null;
  true_color_preview_url?: string | null;
  false_color_preview_url?: string | null;
  true_color_tile_url?: string | null;
  false_color_tile_url?: string | null;
  tile_minzoom?: number;
  tile_maxzoom?: number;
  upload_status: string;
  validation_notes: string | null;
  is_demo: boolean;
  created_at: string;
}

export interface ProcessingJob {
  id: string;
  satellite_image_id: string;
  field_id: string;
  field_name: string | null;
  status: string;
  progress_pct: number;
  current_stage: string;
  config_json: Record<string, unknown>;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface NDVIHistogramBin {
  range: string;
  midpoint: number;
  count: number;
  pct: number;
}

export interface NDVIResult {
  id: string;
  job_id: string;
  field_id: string;
  field_name: string | null;
  satellite_image_id: string;
  acquisition_date: string | null;
  is_available: boolean;
  unavailable_reason: string | null;
  mean_ndvi: number | null;
  min_ndvi: number | null;
  max_ndvi: number | null;
  std_ndvi: number | null;
  valid_pixel_pct: number;
  healthy_area_ha: number;
  moderate_stress_area_ha: number;
  severe_stress_area_ha: number;
  histogram_json: NDVIHistogramBin[];
  overlay_url: string | null;
  tile_url?: string | null;
  tile_minzoom?: number;
  tile_maxzoom?: number;
  overlay_bounds_json: number[] | null;
  disclaimer: string;
  is_demo: boolean;
  created_at: string;
}

export interface SegmentationResult {
  id: string;
  job_id: string;
  field_id: string;
  field_name: string | null;
  satellite_image_id: string;
  acquisition_date: string | null;
  model_name: string;
  model_version: string;
  inference_mode: "trained_weights" | "demo_exploratory" | string;
  healthy_area_ha: number;
  affected_area_ha: number;
  affected_pct: number;
  mean_confidence: number | null;
  overlay_url: string | null;
  tile_url?: string | null;
  tile_minzoom?: number;
  tile_maxzoom?: number;
  overlay_bounds_json: number[] | null;
  affected_regions_geojson: GeoJsonPolygon | null;
  class_breakdown_json: Record<string, number>;
  disclaimer: string;
  is_demo: boolean;
  created_at: string;
}

export interface CropHealthReport {
  id: string;
  field_id: string;
  field_name: string | null;
  job_id: string | null;
  title: string;
  summary_text: string;
  health_status: string;
  ndvi_mean: number | null;
  affected_pct: number;
  metadata_json: Record<string, unknown>;
  is_demo: boolean;
  created_at: string;
}

export interface NotificationItem {
  id: string;
  title: string;
  message: string;
  severity: "info" | "warning" | "critical" | "success";
  is_read: boolean;
  created_at: string;
}

export interface DashboardSummary {
  total_farms: number;
  total_fields: number;
  total_monitored_area_ha: number;
  healthy_crop_area_ha: number;
  stressed_crop_area_ha: number;
  average_ndvi: number | null;
  includes_demo_data: boolean;
  recent_analyses: NDVIResult[];
  recent_jobs: ProcessingJob[];
  ndvi_trend: Array<{
    date: string;
    field_name: string;
    mean_ndvi: number | null;
    healthy_area_ha: number;
    stressed_area_ha: number;
    is_demo: boolean;
  }>;
  notifications: NotificationItem[];
}

export interface FieldHistoryResponse {
  field_id: string;
  field_name: string;
  crop_type: string;
  area_ha: number;
  is_demo: boolean;
  ndvi_series: Array<{
    id: string;
    acquisition_date: string;
    is_available: boolean;
    mean_ndvi: number | null;
    healthy_area_ha: number;
    moderate_stress_area_ha: number;
    severe_stress_area_ha: number;
    valid_pixel_pct: number;
  }>;
  segmentation_series: Array<{
    id: string;
    acquisition_date: string;
    inference_mode: string;
    healthy_area_ha: number;
    affected_area_ha: number;
    affected_pct: number;
  }>;
}

export interface AuditLogItem {
  id: string;
  user_id: string | null;
  user_email: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  ip_address: string | null;
  status: string;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface RoleItem {
  id: string;
  name: string;
  description: string;
  permissions: string[];
}

export interface SystemHealth {
  status: string;
  app_env: string;
  database_dialect: string;
  postgis_enabled: boolean;
  storage_backend: string;
  task_backend: string;
  ml_runtime: string;
  ml_weights_loaded: boolean;
  raster_backend: string;
  database_connected?: boolean;
  storage_connected?: boolean;
  redis_connected?: boolean | null;
  timestamp: string;
}

export interface FarmShare {
  id: string;
  farm_id: string;
  user_id: string;
  user_email: string;
  user_name: string;
  role: "viewer" | "analyst" | "editor" | "owner" | string;
  created_at: string;
  updated_at: string;
}

export interface PublicShareLink {
  id: string;
  farm_id: string;
  report_id: string | null;
  token_prefix: string;
  label: string | null;
  is_active: boolean;
  expires_at: string | null;
  created_at: string;
  share_token?: string | null;
}

export interface PublicSharedView {
  farm_name: string;
  region: string;
  country: string;
  total_area_ha: number;
  label: string | null;
  generated_at: string;
  expires_at: string | null;
  fields: Array<{
    name: string;
    crop_type: string;
    planting_date: string | null;
    area_ha: number;
    boundary: GeoJsonPolygon;
    latest_ndvi: number | null;
    healthy_area_ha: number | null;
    affected_area_ha: number | null;
    affected_pct: number | null;
  }>;
  reports: Array<{
    title: string;
    field_name: string;
    health_status: string;
    ndvi_mean: number | null;
    affected_pct: number;
    summary_text: string;
    created_at: string;
  }>;
  disclaimer: string;
}

export interface STACSceneItem {
  stac_item_id: string;
  collection: string;
  provider: string;
  acquisition_date: string;
  cloud_cover_pct: number | null;
  footprint_geojson: GeoJsonPolygon | null;
  assets: Record<string, string>;
  has_red_nir: boolean;
  has_scl: boolean;
}

export interface STACSearchResponse {
  provider: string;
  field_id: string;
  scenes: STACSceneItem[];
}

export interface STACAcquireResponse {
  satellite_image: SatelliteImage;
  job: ProcessingJob | null;
}

export interface ModelInfo {
  architecture: string;
  framework: string;
  runtime_mode: "trained_weights" | "demo_exploratory" | string;
  weights_loaded: boolean;
  weights_filename: string;
  tile_size_px: number;
  input_channels: string[];
  classes: string[];
  postprocessing: string;
  evaluation_available: boolean;
  evaluation_metrics: {
    test_metrics?: {
      iou: number;
      dice: number;
      precision: number;
      recall: number;
      tp: number;
      fp: number;
      fn: number;
      tn: number;
    };
    best_val_dice?: number;
    split_counts?: {
      train_patches: number;
      val_patches: number;
      test_patches: number;
    };
    spatial_leakage_checked?: boolean;
  } | null;
  evaluation_note: string;
  limitations: string[];
}

export interface NearbyFieldMatch {
  field_id: string;
  farm_id: string;
  field_name: string;
  farm_name: string | null;
  crop_type: string;
  area_ha: number;
  inside_boundary: boolean;
  distance_m: number;
  latest_ndvi: number | null;
}

export interface ReverseGeocodeInfo {
  display_name: string;
  locality: string | null;
  region: string | null;
  country: string | null;
  source: string;
}

export interface LocationDetectResponse {
  latitude: number;
  longitude: number;
  accuracy_m: number | null;
  point_geojson: {
    type: "Point";
    coordinates: [number, number];
  };
  containing_fields: NearbyFieldMatch[];
  nearest_field: NearbyFieldMatch | null;
  nearby_fields: NearbyFieldMatch[];
  reverse_geocode: ReverseGeocodeInfo | null;
  detected_at: string;
}
