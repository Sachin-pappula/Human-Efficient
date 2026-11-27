from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import AdaptiveSelection, ReviewRound, DatasetVersion

router = APIRouter(prefix="/adaptive", tags=["adaptive"])

@router.get("/selections")
def selections(dataset_id: str | None = None, db: Session = Depends(get_db)):
    stmt = select(AdaptiveSelection, ReviewRound, DatasetVersion)\
        .join(ReviewRound, AdaptiveSelection.review_round_id == ReviewRound.id)\
        .join(DatasetVersion, ReviewRound.dataset_version_id == DatasetVersion.id)\
        .order_by(ReviewRound.created_at.desc(), AdaptiveSelection.selection_rank)
    if dataset_id:
        stmt = stmt.where(DatasetVersion.dataset_id == dataset_id)
    rows = db.execute(stmt).all()
    return [
        {
            "id": r.id,
            "reviewRound": rr.round_number,
            "reviewRoundId": rr.id,
            "datasetId": dv.dataset_id,
            "datasetVersion": dv.version_number,
            "selectionRank": r.selection_rank,
            "score": r.score,
            "selectionReason": r.selection_reason,
            "influenceComponent": r.influence_component,
            "diversityComponent": r.diversity_component,
            "subgroupComponent": r.subgroup_component,
            "feedbackComponent": r.feedback_component,
            "selectedCount": rr.selected_count,
            "reviewedCount": rr.reviewed_count,
            "status": rr.status,
        }
        for r, rr, dv in rows
    ]
