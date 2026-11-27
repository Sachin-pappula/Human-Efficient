"""V31 model class registry, dataset compatibility and automatic correction audit.

Revision ID: 0008_v31_class_and_noise_pipeline
Revises: 0007_noise_source
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_v31_class_and_noise_pipeline"
down_revision = "0007_noise_source"
branch_labels = None
depends_on = None


def _has_table(bind, name: str) -> bool:
    return name in sa.inspect(bind).get_table_names()


def _has_column(bind, table: str, column: str) -> bool:
    return column in {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()

    if not _has_table(bind, "model_class_catalog"):
        op.create_table(
            "model_class_catalog",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("model_run_id", sa.String(length=64), sa.ForeignKey("model_runs.id"), nullable=False),
            sa.Column("class_id", sa.Integer(), nullable=False),
            sa.Column("class_name", sa.String(length=100), nullable=False),
            sa.Column("source", sa.String(length=40), nullable=False, server_default="dataset"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("model_run_id", "class_id", name="uq_model_class_catalog_id"),
        )
        op.create_index("ix_model_class_catalog_model_run_id", "model_class_catalog", ["model_run_id"])

    if not _has_table(bind, "dataset_class_catalog"):
        op.create_table(
            "dataset_class_catalog",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("dataset_version_id", sa.String(length=64), sa.ForeignKey("dataset_versions.id"), nullable=False),
            sa.Column("class_name", sa.String(length=100), nullable=False),
            sa.Column("sample_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("match_class_name", sa.String(length=100), nullable=True),
            sa.Column("match_type", sa.String(length=40), nullable=False, server_default="new"),
            sa.Column("mapping_status", sa.String(length=30), nullable=False, server_default="unresolved"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("dataset_version_id", "class_name", name="uq_dataset_class_catalog_class"),
        )
        op.create_index("ix_dataset_class_catalog_dataset_version_id", "dataset_class_catalog", ["dataset_version_id"])

    if not _has_table(bind, "class_mappings"):
        op.create_table(
            "class_mappings",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("dataset_version_id", sa.String(length=64), sa.ForeignKey("dataset_versions.id"), nullable=False),
            sa.Column("source_class_name", sa.String(length=100), nullable=False),
            sa.Column("target_class_name", sa.String(length=100), nullable=True),
            sa.Column("mapping_type", sa.String(length=40), nullable=False, server_default="semantic_candidate"),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="pending"),
            sa.Column("confirmed_by", sa.String(length=120), nullable=False, server_default="system"),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("dataset_version_id", "source_class_name", name="uq_class_mapping_source"),
        )
        op.create_index("ix_class_mappings_dataset_version_id", "class_mappings", ["dataset_version_id"])

    if not _has_table(bind, "automatic_corrections"):
        op.create_table(
            "automatic_corrections",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column("sample_id", sa.String(length=64), sa.ForeignKey("dataset_samples.id"), nullable=False),
            sa.Column("dataset_version_id", sa.String(length=64), sa.ForeignKey("dataset_versions.id"), nullable=False),
            sa.Column("model_run_id", sa.String(length=64), sa.ForeignKey("model_runs.id"), nullable=False),
            sa.Column("old_label", sa.String(length=100), nullable=False),
            sa.Column("proposed_label", sa.String(length=100), nullable=False),
            sa.Column("final_label", sa.String(length=100), nullable=True),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="proposed"),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
            sa.Column("suspicion_score", sa.Float(), nullable=False, server_default="0"),
            sa.Column("neighbor_support", sa.Float(), nullable=False, server_default="0"),
            sa.Column("recheck_prediction", sa.String(length=100), nullable=True),
            sa.Column("recheck_confidence", sa.Float(), nullable=False, server_default="0"),
            sa.Column("reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("resolved_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_automatic_corrections_sample_id", "automatic_corrections", ["sample_id"])
        op.create_index("ix_automatic_corrections_dataset_version_id", "automatic_corrections", ["dataset_version_id"])
        op.create_index("ix_automatic_corrections_model_run_id", "automatic_corrections", ["model_run_id"])

    evidence_columns = {
        "prediction_source": sa.String(length=30),
        "oof_fold": sa.Integer(),
        "top_margin": sa.Float(),
        "neighbor_support": sa.Float(),
        "decision_band": sa.String(length=40),
    }
    defaults = {
        "prediction_source": "training_set",
        "top_margin": 0.0,
        "neighbor_support": 0.0,
        "decision_band": "review",
    }
    for name, typ in evidence_columns.items():
        if not _has_column(bind, "sample_evidence", name):
            nullable = name == "oof_fold"
            op.add_column("sample_evidence", sa.Column(name, typ, nullable=nullable, server_default=None if nullable else str(defaults[name])))
            if not nullable:
                op.alter_column("sample_evidence", name, server_default=None)


def downgrade() -> None:
    # Deliberately conservative: keep user-created audit data on downgrade.
    pass
