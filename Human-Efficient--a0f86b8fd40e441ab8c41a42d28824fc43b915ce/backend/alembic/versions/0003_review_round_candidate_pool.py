from alembic import op
import sqlalchemy as sa

revision = "0003_review_round_candidate_pool"
down_revision = "0002_provenance_decision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("review_rounds")}
    if "candidate_pool_count" not in columns:
        op.add_column(
            "review_rounds",
            sa.Column("candidate_pool_count", sa.Integer(), nullable=False, server_default="0"),
        )
        op.alter_column("review_rounds", "candidate_pool_count", server_default=None)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("review_rounds")}
    if "candidate_pool_count" in columns:
        op.drop_column("review_rounds", "candidate_pool_count")
