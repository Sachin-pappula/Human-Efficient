from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import ModelRun, ModelMetric
router = APIRouter(tags=["comparison"])

@router.get("/comparisons")
def comparisons(db: Session = Depends(get_db)):
    models = db.scalars(select(ModelRun).order_by(ModelRun.version)).all()
    rows = []
    for m in models:
        metric = db.scalar(select(ModelMetric).where(ModelMetric.model_run_id == m.id))
        if not metric: continue
        rows.append({"id": m.id, "version": m.version, "status": m.status, "datasetVersionId": m.dataset_version_id, "accuracy": metric.accuracy, "macroF1": metric.macro_f1, "classGap": metric.class_gap, "trainingTime": m.training_time, "reviewEffort": metric.review_effort})
    return rows
