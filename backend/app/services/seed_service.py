from __future__ import annotations

import hashlib
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.core.storage import generate_storage_key, storage_service
from app.geospatial.area import polygon_area_hectares
from app.geospatial.raster_io import RasterMetadata, write_geotiff
from app.geospatial.validator import infer_band_mapping
from app.models.farm import AgriculturalField, Farm
from app.models.imagery import ImageProcessingJob, SatelliteImageMetadata
from app.models.user import Permission, Role, User
from app.services.processing_pipeline import execute_processing_job

ROLE_DEFINITIONS: dict[str, tuple[str, list[str]]] = {
    "admin": (
        "Platform administrator with user, role, system health, and audit governance access.",
        [
            "farms:read", "farms:write", "imagery:upload", "jobs:run",
            "reports:export", "admin:users", "admin:audit", "admin:health",
        ],
    ),
    "analyst": (
        "Agronomy & geospatial analyst who manages farms, uploads imagery, runs U-Net/NDVI jobs, and exports reports.",
        ["farms:read", "farms:write", "imagery:upload", "jobs:run", "reports:export"],
    ),
    "viewer": (
        "Read-only stakeholder who inspects dashboards, maps, analytics, and exported reports.",
        ["farms:read", "reports:export"],
    ),
}


def ensure_roles_and_permissions(db: Session) -> dict[str, Role]:
    perm_map: dict[str, Permission] = {}
    all_codes = sorted({code for _, (_, codes) in ROLE_DEFINITIONS.items() for code in codes})
    for code in all_codes:
        perm = db.query(Permission).filter(Permission.code == code).first()
        if perm is None:
            perm = Permission(code=code, description=f"Permission for {code}")
            db.add(perm)
            db.flush()
        perm_map[code] = perm

    roles: dict[str, Role] = {}
    for role_name, (desc, codes) in ROLE_DEFINITIONS.items():
        role = db.query(Role).filter(Role.name == role_name).first()
        if role is None:
            role = Role(name=role_name, description=desc)
            role.permissions = [perm_map[c] for c in codes]
            db.add(role)
            db.flush()
        roles[role_name] = role
    db.commit()
    return roles


def _build_synthetic_sentinel2_geotiff(
    out_path: Path,
    bounds: list[float],
    stress_center: tuple[float, float],
    stress_severity: float,
    seed: int,
) -> int:
    """Create a realistic 4-band (B, G, R, NIR) georeferenced Sentinel-2-like GeoTIFF for demo verification."""
    rng = np.random.default_rng(seed)
    width, height = 192, 192
    min_lon, min_lat, max_lon, max_lat = bounds
    scale_x = (max_lon - min_lon) / width
    scale_y = (max_lat - min_lat) / height

    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    yn = yy / height
    xn = xx / width

    # Base healthy canopy reflectance (scaled 0..10000 like Sentinel-2 L2A)
    blue = np.full((height, width), 420.0, dtype=np.float32) + rng.normal(0, 18, (height, width))
    green = np.full((height, width), 780.0, dtype=np.float32) + rng.normal(0, 25, (height, width))
    red = np.full((height, width), 520.0, dtype=np.float32) + rng.normal(0, 25, (height, width))
    nir = np.full((height, width), 3450.0, dtype=np.float32) + rng.normal(0, 80, (height, width))

    # Add realistic localized vegetation stress patch(es)
    cy, cx = stress_center
    dist = np.sqrt(((yn - cy) * 1.1) ** 2 + ((xn - cx) * 0.9) ** 2)
    patch = np.exp(-((dist / 0.18) ** 2)) * stress_severity

    # Secondary smaller stress pocket
    dist2 = np.sqrt(((yn - (1.0 - cy * 0.7)) ** 2) + ((xn - (1.0 - cx * 0.75)) ** 2))
    patch2 = np.exp(-((dist2 / 0.11) ** 2)) * (stress_severity * 0.75)

    combined_stress = np.clip(patch + patch2, 0.0, 1.0)
    red = red + combined_stress * 1450.0
    nir = nir - combined_stress * 1950.0
    green = green + combined_stress * 220.0

    # Add subtle NoData corner border (3x3 pixels) to verify NoData masking
    nodata_val = -9999.0
    stack = np.stack([blue, green, red, nir], axis=0).astype(np.float32)
    stack[:, :3, :3] = nodata_val

    meta = RasterMetadata(
        width=width,
        height=height,
        band_count=4,
        dtype="float32",
        crs_epsg=4326,
        crs_proj4="EPSG:4326",
        nodata=nodata_val,
        pixel_scale_x=scale_x,
        pixel_scale_y=scale_y,
        origin_x=min_lon,
        origin_y=max_lat,
        bounds=(min_lon, min_lat, max_lon, max_lat),
        bounds_wgs84=bounds,
        bounds_geojson={},
        backend_used="seed",
    )
    write_geotiff(out_path, stack, meta, nodata=nodata_val)
    return int(out_path.stat().st_size)


def seed_demo_data(db: Session) -> None:
    """Populate initial RBAC roles and clearly labeled demo agricultural dataset if empty."""
    settings = get_settings()
    roles = ensure_roles_and_permissions(db)
    if not settings.enable_demo_seed:
        return

    # Demo user passwords come from env if supplied, else deterministic dev-only defaults
    demo_analyst_email = "analyst@crophealth.demo"
    demo_admin_email = "admin@crophealth.demo"
    demo_analyst_pw = os.environ.get("DEMO_ANALYST_PASSWORD", "AnalystDemo#2026")
    demo_admin_pw = os.environ.get("DEMO_ADMIN_PASSWORD", "AdminDemo#2026")

    analyst = db.query(User).filter(User.email == demo_analyst_email).first()
    if analyst is None:
        analyst = User(
            email=demo_analyst_email,
            full_name="Priyanshu Harsh (Demo Analyst)",
            organization="B.Tech CSE-DS Research Team",
            password_hash=hash_password(demo_analyst_pw),
            role_id=roles["analyst"].id,
            is_active=True,
        )
        db.add(analyst)
        db.flush()

    admin = db.query(User).filter(User.email == demo_admin_email).first()
    if admin is None:
        admin = User(
            email=demo_admin_email,
            full_name="Dr. Honey Sharma (Demo Admin)",
            organization="Department of CSE - Data Science",
            password_hash=hash_password(demo_admin_pw),
            role_id=roles["admin"].id,
            is_active=True,
        )
        db.add(admin)
        db.flush()

    db.commit()

    if db.query(Farm).count() > 0:
        return

    # Seed realistic Nashik / Godavari Basin agricultural demo farm with 2 fields & multi-date scenes
    farm_boundary = {
        "type": "Polygon",
        "coordinates": [
            [
                [73.760, 19.985],
                [73.782, 19.985],
                [73.782, 20.002],
                [73.760, 20.002],
                [73.760, 19.985],
            ]
        ],
    }
    farm = Farm(
        owner_id=analyst.id,
        name="Sahyadri Precision Agro Station (Demo)",
        region="Nashik, Maharashtra",
        country="India",
        description="Demonstration multispectral study area with Sentinel-2-compatible synthetic bands.",
        boundary=farm_boundary,
        total_area_ha=polygon_area_hectares(farm_boundary),
        is_demo=True,
    )
    db.add(farm)
    db.flush()

    fields_spec = [
        {
            "name": "North Block A — Irrigated Wheat (Demo)",
            "crop_type": "Wheat",
            "planting_date": date.today() - timedelta(days=65),
            "bounds": [73.762, 19.993, 73.771, 20.000],
            "scenes": [
                (date.today() - timedelta(days=28), (0.38, 0.42), 0.35, 101),
                (date.today() - timedelta(days=14), (0.42, 0.48), 0.62, 102),
                (date.today() - timedelta(days=3), (0.44, 0.50), 0.82, 103),
            ],
        },
        {
            "name": "South Block B — Vineyard Canopy (Demo)",
            "crop_type": "Grapes",
            "planting_date": date.today() - timedelta(days=140),
            "bounds": [73.772, 19.987, 73.780, 19.994],
            "scenes": [
                (date.today() - timedelta(days=16), (0.60, 0.35), 0.25, 201),
                (date.today() - timedelta(days=2), (0.62, 0.38), 0.30, 202),
            ],
        },
    ]

    for spec in fields_spec:
        min_lon, min_lat, max_lon, max_lat = spec["bounds"]
        poly = {
            "type": "Polygon",
            "coordinates": [
                [
                    [min_lon, min_lat],
                    [max_lon, min_lat],
                    [max_lon, max_lat],
                    [min_lon, max_lat],
                    [min_lon, min_lat],
                ]
            ],
        }
        field = AgriculturalField(
            farm_id=farm.id,
            name=spec["name"],
            crop_type=spec["crop_type"],
            planting_date=spec["planting_date"],
            boundary=poly,
            area_ha=polygon_area_hectares(poly),
            crs_epsg=4326,
            notes="Sample study plot generated for demonstration and pipeline verification.",
            is_demo=True,
        )
        db.add(field)
        db.flush()

        for acq_date, stress_center, severity, seed in spec["scenes"]:
            with tempfile.TemporaryDirectory(prefix="seed_tif_") as tmp_str:
                tif_path = Path(tmp_str) / f"demo_{acq_date.isoformat()}.tif"
                file_size = _build_synthetic_sentinel2_geotiff(
                    tif_path,
                    bounds=spec["bounds"],
                    stress_center=stress_center,
                    stress_severity=severity,
                    seed=seed,
                )
                sha256 = hashlib.sha256(tif_path.read_bytes()).hexdigest()
                storage_key = generate_storage_key(f"imagery/{field.id}", "tif")
                storage_service.put_file(storage_key, tif_path, content_type="image/tiff")

            band_map, notes = infer_band_mapping(4)
            sat_img = SatelliteImageMetadata(
                field_id=field.id,
                uploaded_by_id=analyst.id,
                original_filename=f"sentinel2_demo_{acq_date.isoformat()}.tif",
                storage_key=storage_key,
                file_size_bytes=file_size,
                sha256_checksum=sha256,
                mime_type="image/tiff",
                source_sensor="Sentinel-2 L2A (Demo Synthetic)",
                acquisition_date=acq_date,
                crs_epsg=4326,
                crs_proj4="EPSG:4326",
                width_px=192,
                height_px=192,
                band_count=4,
                band_mapping_json=band_map,
                nodata_value=-9999.0,
                cloud_cover_pct=4.2,
                bounds_geojson=poly,
                footprint=poly,
                upload_status="validated",
                validation_notes=notes,
                is_demo=True,
            )
            db.add(sat_img)
            db.flush()

            job = ImageProcessingJob(
                satellite_image_id=sat_img.id,
                field_id=field.id,
                submitted_by_id=analyst.id,
                status="queued",
                progress_pct=0,
                current_stage="Queued",
                config_json={
                    "red_band": 3,
                    "nir_band": 4,
                    "ndvi_stress_threshold": 0.35,
                    "min_component_pixels": 12,
                    "run_segmentation": True,
                },
            )
            db.add(job)
            db.commit()
            execute_processing_job(job.id)
