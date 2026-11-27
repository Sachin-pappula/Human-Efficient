from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pathlib import Path
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db, engine
from app.services.schema_service import diagnostics, ensure_runtime_schema

router = APIRouter(tags=["core"])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    """Runtime health check used by the frontend connection indicator."""
    settings = get_settings()
    db_ok = False
    db_error = None
    schema_ok = False
    missing_tables: list[str] = []
    missing_columns: dict[str, list[str]] = {}
    repair_report: dict = {}

    try:
        db.execute(text("SELECT 1"))
        db_ok = True
        repair_report = ensure_runtime_schema(db.bind)
        report = diagnostics(db.bind)
        missing_tables = report["missing_tables"]
        missing_columns = report["missing_columns"]
        schema_ok = report["ready"]
    except Exception as exc:  # pragma: no cover
        db_error = f"{type(exc).__name__}: {exc}"

    try:
        storage_path = Path(settings.upload_dir).resolve()
        storage_path.mkdir(parents=True, exist_ok=True)
        storage_ok = storage_path.is_dir()
        storage_value = str(storage_path)
    except Exception as exc:  # pragma: no cover
        storage_ok = False
        storage_value = f"unavailable: {type(exc).__name__}: {exc}"

    healthy = db_ok and schema_ok and storage_ok
    payload = {
        "status": "ok" if healthy else "degraded",
        "service": settings.app_name,
        "database": "connected" if db_ok else "disconnected",
        "schema": "ready" if schema_ok else "not_ready",
        "missingTables": missing_tables,
        "missingColumns": missing_columns,
        "schemaRepair": {
            "createdTables": repair_report.get("created_tables", []),
            "addedColumns": repair_report.get("added_columns", []),
            "errors": repair_report.get("errors", []),
        },
        "storage": "ready" if storage_ok else "unavailable",
        "storagePath": storage_value,
    }
    if db_error:
        payload["databaseError"] = db_error
    return JSONResponse(status_code=200 if healthy else 503, content=payload)
