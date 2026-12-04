from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE) if DEFAULT_ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Crop Health Monitoring Platform"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api"

    # Database (PostgreSQL+PostGIS in production, SQLite fallback for local dev/test)
    database_url: str = Field(
        default=f"sqlite:///{(PROJECT_ROOT / 'data' / 'crop_health.db').as_posix()}"
    )

    # Object storage (MinIO/S3 or restricted local storage)
    storage_backend: Literal["local", "s3"] = "local"
    local_storage_root: str = Field(
        default=str(PROJECT_ROOT / "data" / "object_store")
    )
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket_name: str = "crop-imagery"
    s3_region: str = "us-east-1"
    s3_use_ssl: bool = False

    # Task queue
    task_backend: Literal["background", "celery"] = "background"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Auth & Security
    jwt_secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Geospatial & ML limits
    max_upload_size_mb: int = 250
    max_raster_width: int = 12000
    max_raster_height: int = 12000
    max_raster_bands: int = 16
    tile_size: int = 256
    unet_weights_path: str = str(PROJECT_ROOT / "ml_models" / "weights" / "unet_crop_stress.pt")
    enable_demo_seed: bool = False

    # Automatic Satellite Retrieval (Copernicus Data Space STAC / Sentinel Hub / Public COG fallback)
    stac_api_url: str = "https://stac.dataspace.copernicus.eu/v1/"
    stac_collection: str = "sentinel-2-l2a"
    stac_fallback_url: str = "https://earth-search.aws.element84.com/v1"
    cdse_token_url: str = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"  # noqa: S105
    cdse_client_id: str = ""
    cdse_client_secret: str = ""
    sentinel_hub_base_url: str = "https://sh.dataspace.copernicus.eu"
    sentinel_hub_client_id: str = ""
    sentinel_hub_client_secret: str = ""
    auto_acquisition_timeout_sec: int = 60

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_secret_length(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters long.")
        return value

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def resolved_local_storage_root(self) -> Path:
        path = Path(self.local_storage_root)
        if not path.is_absolute():
            path = (PROJECT_ROOT / path).resolve()
        return path

    @property
    def resolved_unet_weights_path(self) -> Path:
        path = Path(self.unet_weights_path)
        if not path.is_absolute():
            path = (PROJECT_ROOT / path).resolve()
        return path

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.app_env == "production":
        if settings.debug:
            raise ValueError("DEBUG must be false in production.")
        if "CHANGE_ME" in settings.jwt_secret_key:
            raise ValueError("JWT_SECRET_KEY must be set to a secure random secret in production.")
    return settings
