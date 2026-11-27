from alembic import op
import sqlalchemy as sa

revision = "0007_noise_source"
down_revision = "0006_review_budget"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("dataset_versions")}
    if "noise_source" not in columns:
        op.add_column(
            "dataset_versions",
            sa.Column("noise_source", sa.String(length=40), nullable=False, server_default="not_available"),
        )
        bind.execute(
            sa.text(
                "UPDATE dataset_versions SET noise_source = :source WHERE id = :seed_id"
            ),
            {"source": "controlled_research", "seed_id": "dv-cifar10-v1"},
        )
        bind.execute(
            sa.text(
                "UPDATE dataset_versions SET noise_source = :source "
                "WHERE noise_rate IS NOT NULL AND noise_rate > 0 AND noise_source = 'not_available'"
            ),
            {"source": "legacy_metadata"},
        )
        op.alter_column("dataset_versions", "noise_source", server_default=None)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("dataset_versions")}
    if "noise_source" in columns:
        op.drop_column("dataset_versions", "noise_source")
