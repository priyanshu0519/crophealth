"""sharing_and_stac_provenance

Revision ID: 20261204_0002
Revises: 179d1f5c9eaa
Create Date: 2026-12-04 16:15:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261204_0002"
down_revision: str | None = "179d1f5c9eaa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "farm_shares",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("farm_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("granted_by_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["farm_id"], ["farms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["granted_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("farm_id", "user_id", name="uq_farm_share_farm_user"),
    )
    with op.batch_alter_table("farm_shares", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_farm_shares_farm_id"), ["farm_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_farm_shares_user_id"), ["user_id"], unique=False)
        batch_op.create_index("ix_farm_shares_user_farm", ["user_id", "farm_id"], unique=False)

    op.create_table(
        "public_share_links",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("farm_id", sa.String(length=36), nullable=False),
        sa.Column("report_id", sa.String(length=36), nullable=True),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("token_prefix", sa.String(length=16), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=True),
        sa.Column("created_by_id", sa.String(length=36), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["farm_id"], ["farms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["report_id"], ["crop_health_reports.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_public_share_token_hash"),
    )
    with op.batch_alter_table("public_share_links", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_public_share_links_farm_id"), ["farm_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_public_share_links_report_id"), ["report_id"], unique=False)
        batch_op.create_index("ix_public_share_farm_active", ["farm_id", "is_active"], unique=False)

    with op.batch_alter_table("satellite_images", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("acquisition_mode", sa.String(length=40), server_default="manual_upload", nullable=False)
        )
        batch_op.add_column(sa.Column("stac_collection", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("stac_item_id", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("source_assets_json", sa.JSON(), server_default="{}", nullable=False))
        batch_op.add_column(sa.Column("scl_storage_key", sa.String(length=512), nullable=True))
        batch_op.create_index(batch_op.f("ix_satellite_images_stac_item_id"), ["stac_item_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("satellite_images", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_satellite_images_stac_item_id"))
        batch_op.drop_column("scl_storage_key")
        batch_op.drop_column("source_assets_json")
        batch_op.drop_column("stac_item_id")
        batch_op.drop_column("stac_collection")
        batch_op.drop_column("acquisition_mode")

    op.drop_table("public_share_links")
    op.drop_table("farm_shares")
