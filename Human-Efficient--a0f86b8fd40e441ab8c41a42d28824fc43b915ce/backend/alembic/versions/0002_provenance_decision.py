from alembic import op
import sqlalchemy as sa

revision = "0002_provenance_decision"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("label_provenance")}
    if "decision" not in columns:
        op.add_column(
            "label_provenance",
            sa.Column("decision", sa.String(length=20), nullable=False, server_default="CORRECT"),
        )
        op.alter_column("label_provenance", "decision", server_default=None)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("label_provenance")}
    if "decision" in columns:
        op.drop_column("label_provenance", "decision")
