from alembic import op
import sqlalchemy as sa

from app.db.session import Base
import app.models  # noqa: F401 - registers all ORM tables with Base.metadata

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the complete runtime schema for a fresh installation.

    Earlier project versions used a no-op initial revision while relying on
    SQLAlchemy create_all() at application startup. That made a clean
    `alembic upgrade head` fail because later migrations assumed the tables
    already existed. Creating the ORM schema here keeps fresh installs and
    existing installations compatible; later revisions remain idempotent.
    """
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    # Preserve data for the application runtime. Use SQLAlchemy/DB backup tools
    # for destructive resets rather than dropping user data automatically.
    pass
