from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import ExperimentRun, ExperimentResult
router = APIRouter(prefix="/experiments", tags=["experiments"])

@router.get("")
def experiments(db: Session = Depends(get_db)):
    runs = db.scalars(select(ExperimentRun).order_by(ExperimentRun.method)).all()
    out = []
    for r in runs:
        res = db.scalar(select(ExperimentResult).where(ExperimentResult.experiment_run_id == r.id))
        out.append({"id": r.id, "name": r.name, "method": r.method, "k": r.k, "reviewRound": r.review_round, "startedAt": r.started_at.isoformat(timespec="seconds"), "completedAt": r.completed_at.isoformat(timespec="seconds") if r.completed_at else None, "precisionAtK": res.precision_at_k if res else 0, "recallAtK": res.recall_at_k if res else 0, "noisyFound": res.noisy_found if res else 0, "accuracy": res.accuracy if res else 0, "macroF1": res.macro_f1 if res else 0, "classGap": res.class_gap if res else 0, "reviewEffort": res.review_effort if res else 0, "computeTime": res.compute_time if res else 0})
    return out
