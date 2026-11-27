import logging
from contextlib import asynccontextmanager

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect

from app.api.router import api_router
from app.core.config import get_settings
from app.db.session import Base, engine, SessionLocal
import app.models  # noqa: F401
from app.services.seed_service import seed_demo, reconcile_review_queue_state, reconcile_human_review_routing
from app.services.schema_service import ensure_runtime_schema

settings = get_settings()
logger = logging.getLogger(__name__)


def _run_migrations() -> None:
    """Bring the local database schema to the current Alembic head."""
    from pathlib import Path
    # main.py -> app/ -> backend/; alembic.ini is in backend/.
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
    command.upgrade(cfg, "head")


@asynccontextmanager
async def lifespan(app: FastAPI):
    migration_error = None
    try:
        # Run migrations first, then perform a non-destructive runtime schema sync.
        # This also repairs databases created by older project versions whose Alembic
        # revision is ahead of the actual tables/columns on disk.
        _run_migrations()
    except Exception as exc:
        migration_error = exc
        logger.exception("Database migration failed during startup: %s", exc)

    try:
        sync_report = ensure_runtime_schema(engine)
        if not sync_report["ready"]:
            logger.error("Runtime schema is not fully ready: %s", sync_report)
        elif migration_error is not None:
            logger.warning("Migration failed but runtime schema repair completed successfully.")
    except Exception:
        logger.exception("Runtime schema repair failed")

    db = None
    try:
        db = SessionLocal()
        # Seed research metadata only when the database is empty. Uploaded user
        # datasets are never overwritten.
        seed_demo(db)
        reconcile_review_queue_state(db)
        reconcile_human_review_routing(db)
    except Exception:
        logger.exception("Startup seed/reconciliation failed")
        if db is not None:
            db.rollback()
    finally:
        if db is not None:
            db.close()
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router, prefix=settings.api_prefix)


@app.get("/", tags=["core"])
def root():
    return {"name": settings.app_name, "version": "0.1.0", "docs": "/docs"}
