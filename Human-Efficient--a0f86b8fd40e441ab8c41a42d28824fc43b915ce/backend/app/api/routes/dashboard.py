from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.dashboard_service import dashboard
from app.services.schema_service import ensure_runtime_schema

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db)):
    """Return dashboard data, self-healing legacy schema mismatches once if needed."""
    try:
        return dashboard(db)
    except SQLAlchemyError as first_error:
        db.rollback()
        repair = ensure_runtime_schema(db.bind)
        if not repair["ready"]:
            raise HTTPException(status_code=503, detail=(
                "Database schema is incomplete after repair: "
                f"missing tables={repair['missing_tables']}, "
                f"missing columns={repair['missing_columns']}, "
                f"errors={repair['errors']}"
            )) from first_error
        try:
            return dashboard(db)
        except SQLAlchemyError as second_error:
            db.rollback()
            raise HTTPException(status_code=503, detail=(
                "Dashboard query still fails after database repair. "
                f"Please restart FastAPI. Details: {type(second_error).__name__}: {second_error}"
            )) from second_error
