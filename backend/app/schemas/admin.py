from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class RoleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str
    permissions: list[str]


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str | None
    user_email: str | None = None
    action: str
    resource_type: str
    resource_id: str | None
    ip_address: str | None
    status: str
    details_json: dict[str, Any]
    created_at: datetime


class SystemHealthResponse(BaseModel):
    status: str
    app_env: str
    database_dialect: str
    postgis_enabled: bool
    storage_backend: str
    task_backend: str
    ml_runtime: str
    ml_weights_loaded: bool
    raster_backend: str
    database_connected: bool = True
    storage_connected: bool = True
    redis_connected: bool | None = None
    timestamp: datetime
