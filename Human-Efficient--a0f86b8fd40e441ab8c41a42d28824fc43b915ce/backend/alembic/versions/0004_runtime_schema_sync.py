from alembic import op
import sqlalchemy as sa

revision = "0004_runtime_schema_sync"
down_revision = "0003_review_round_candidate_pool"
branch_labels = None
depends_on = None


def _columns(bind, table_name: str) -> set[str]:
    inspector = sa.inspect(bind)
    return {c["name"] for c in inspector.get_columns(table_name)}


def _add_if_missing(bind, table_name: str, column_name: str, column: sa.Column) -> None:
    if column_name not in _columns(bind, table_name):
        op.add_column(table_name, column)


def upgrade() -> None:
    """Bring databases created by earlier app versions up to the V12 runtime schema.

    Earlier releases relied on Base.metadata.create_all(), which does not alter
    existing PostgreSQL tables. This migration fills in runtime columns that
    were added after those databases were first created.
    """
    bind = op.get_bind()

    # Alembic uses VARCHAR(32) for version_num by default, but older project
    # revisions use longer human-readable IDs. Expand it before revision 0005.
    if bind.dialect.name == "postgresql":
        try:
            op.alter_column("alembic_version", "version_num", type_=sa.String(length=255))
        except Exception:
            pass

    # Review queue fields used by GET /api/review-queue and review submission.
    _add_if_missing(
        bind,
        "review_queue",
        "queue_status",
        sa.Column("queue_status", sa.String(length=30), nullable=False, server_default="pending"),
    )
    _add_if_missing(
        bind,
        "review_queue",
        "priority_reason",
        sa.Column("priority_reason", sa.Text(), nullable=False, server_default=""),
    )

    # Review-round candidate pool field used by V10+ adaptive/review APIs.
    _add_if_missing(
        bind,
        "review_rounds",
        "candidate_pool_count",
        sa.Column("candidate_pool_count", sa.Integer(), nullable=False, server_default="0"),
    )

    # Provenance decision field used by the V9+ audit trail.
    _add_if_missing(
        bind,
        "label_provenance",
        "decision",
        sa.Column("decision", sa.String(length=20), nullable=False, server_default="CORRECT"),
    )

    # Remove temporary server defaults so ORM defaults remain authoritative.
    for table_name, column_name in (
        ("review_queue", "queue_status"),
        ("review_queue", "priority_reason"),
        ("review_rounds", "candidate_pool_count"),
        ("label_provenance", "decision"),
    ):
        try:
            op.alter_column(table_name, column_name, server_default=None)
        except Exception:
            # Some PostgreSQL-compatible environments may already have no
            # server default. The column itself is what matters for runtime.
            pass


def downgrade() -> None:
    # Keep this migration intentionally conservative for existing project data.
    # Do not drop columns that may contain user/review history.
    pass
