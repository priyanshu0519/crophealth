from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

from geoalchemy2 import Geometry
from shapely import wkt
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from sqlalchemy import Text, create_engine, event
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base."""


class SpatialGeometry(TypeDecorator[Any]):
    """Cross-dialect spatial geometry column.

    Uses native PostGIS ``Geometry`` (SRID 4326) with spatial indexing on PostgreSQL,
    and falls back to WKT/GeoJSON text serialization on SQLite for local dev/testing.
    """

    impl = Text
    cache_ok = True

    def __init__(self, geometry_type: str = "POLYGON", srid: int = 4326) -> None:
        super().__init__()
        self.geometry_type = geometry_type
        self.srid = srid
        self.spatial_index = True
        self.use_typmod = True
        self.dimension = 2
        self.use_N_D_index = False

    def load_dialect_impl(self, dialect: Dialect | None) -> Any:
        if dialect is None:
            return Geometry(geometry_type=self.geometry_type, srid=self.srid, spatial_index=True)
        if dialect.name == "postgresql":
            return dialect.type_descriptor(
                Geometry(geometry_type=self.geometry_type, srid=self.srid, spatial_index=True)
            )
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        if value is None:
            return None
        if isinstance(value, dict):
            geom = shape(value)
        elif isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("{"):
                geom = shape(json.loads(stripped))
            else:
                geom = wkt.loads(stripped)
        elif hasattr(value, "wkt"):
            geom = value
        else:
            raise ValueError("Unsupported geometry value.")

        if self.geometry_type == "MULTIPOLYGON" and isinstance(geom, Polygon):
            geom = MultiPolygon([geom])
        wkt_str = geom.wkt

        if dialect.name == "postgresql":
            return f"SRID={self.srid};{wkt_str}"
        return wkt_str

    def process_result_value(self, value: Any, dialect: Dialect) -> dict[str, Any] | None:
        if value is None:
            return None
        if dialect.name == "postgresql":
            from geoalchemy2.shape import to_shape

            geom = to_shape(value)
            return mapping(geom)
        if isinstance(value, str):
            if value.strip().startswith("{"):
                return json.loads(value)
            return mapping(wkt.loads(value))
        return None


def _build_engine():
    settings = get_settings()
    url = settings.database_url
    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        db_file = url.replace("sqlite:///", "", 1)
        if db_file and db_file != ":memory:":
            Path(db_file).parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False}

    eng = create_engine(
        url,
        pool_pre_ping=True,
        connect_args=connect_args,
        future=True,
    )

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_conn, _connection_record) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()

    return eng


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, class_=Session)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and ensure closure."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
