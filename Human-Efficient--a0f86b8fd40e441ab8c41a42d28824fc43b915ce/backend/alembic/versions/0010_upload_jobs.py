"""Persistent asynchronous upload/inspection jobs.

Revision ID: 0010_upload_jobs
Revises: 0009_generic_upload_bundle_and_splits
"""
from alembic import op
import sqlalchemy as sa

revision = "0010_upload_jobs"
down_revision = "0009_generic_upload_bundle_and_splits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "upload_jobs" not in inspector.get_table_names():
        op.create_table(
            "upload_jobs",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="queued"),
            sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("dataset_id", sa.String(length=64), nullable=True),
            sa.Column("total_files", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_bytes", sa.BigInteger(), nullable=False, server_default="0"),
            sa.Column("result_json", sa.Text(), nullable=False, server_default=""),
            sa.Column("manifest_path", sa.String(length=500), nullable=False, server_default=""),
            sa.Column("message", sa.Text(), nullable=False, server_default=""),
            sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"]),
        )
        op.create_index("ix_upload_jobs_status", "upload_jobs", ["status"])
        op.create_index("ix_upload_jobs_dataset_id", "upload_jobs", ["dataset_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if "upload_jobs" in sa.inspect(bind).get_table_names():
        op.drop_index("ix_upload_jobs_dataset_id", table_name="upload_jobs")
        op.drop_index("ix_upload_jobs_status", table_name="upload_jobs")
        op.drop_table("upload_jobs")
