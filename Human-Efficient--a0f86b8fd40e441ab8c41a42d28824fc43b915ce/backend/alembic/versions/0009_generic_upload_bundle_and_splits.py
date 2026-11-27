"""Generic upload bundle support metadata: dataset split on samples.

Revision ID: 0009_generic_upload_bundle_and_splits
Revises: 0008_v31_class_and_noise_pipeline
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_generic_upload_bundle_and_splits"
down_revision = "0008_v31_class_and_noise_pipeline"
branch_labels = None
depends_on = None


def _has_column(bind, table: str, column: str) -> bool:
    return column in {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    if not _has_column(bind, "dataset_samples", "dataset_split"):
        op.add_column(
            "dataset_samples",
            sa.Column("dataset_split", sa.String(length=30), nullable=False, server_default="unspecified"),
        )
        op.create_index("ix_dataset_samples_dataset_split", "dataset_samples", ["dataset_split"])
        op.alter_column("dataset_samples", "dataset_split", server_default=None)


def downgrade() -> None:
    bind = op.get_bind()
    if _has_column(bind, "dataset_samples", "dataset_split"):
        op.drop_index("ix_dataset_samples_dataset_split", table_name="dataset_samples")
        op.drop_column("dataset_samples", "dataset_split")
