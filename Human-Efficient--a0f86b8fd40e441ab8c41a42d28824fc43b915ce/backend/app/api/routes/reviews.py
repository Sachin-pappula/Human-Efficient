from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import joinedload
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import Review, Dataset, DatasetVersion
from app.schemas.common import ReviewCreate, HumanLabelReviewCreate, DisagreeReviewCreate
from app.services.review_service import submit_review, submit_human_label, submit_disagreement
from app.services.versioning_service import finalize_review_round
from app.services.serializers import review_to_dict, _available_labels_from_sample
router = APIRouter(tags=["reviews"])

@router.get("/review-queue")
def review_queue(dataset_id: str | None = None, db: Session = Depends(get_db)):
    from app.models import ReviewQueueItem, DatasetSample, ReviewRound
    if dataset_id:
        dataset = db.get(Dataset, dataset_id)
        if not dataset or not dataset.active_version_id:
            return []
        round_stmt = (
            select(ReviewRound)
            .where(ReviewRound.dataset_version_id == dataset.active_version_id)
            .order_by(ReviewRound.created_at.desc())
        )
    else:
        # The global Review Queue follows the active version of a real uploaded
        # dataset. A completed round remains visible until its successor version
        # is created, so the user can still finalize it from the global page.
        round_stmt = (
            select(ReviewRound)
            .join(DatasetVersion, ReviewRound.dataset_version_id == DatasetVersion.id)
            .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
            .where(Dataset.id != "ds-cifar10")
            # Only expose a round that belongs to the dataset's active version.
            # This keeps a completed round available until it is finalized, but
            # prevents an old v1 round from reappearing after v2 becomes active.
            .where(ReviewRound.dataset_version_id == Dataset.active_version_id)
            .order_by(ReviewRound.created_at.desc())
        )
        round_row = db.scalar(round_stmt)
        if not round_row:
            return []
    if dataset_id:
        round_row = db.scalar(round_stmt)
    if not round_row:
        return []
    round_version = db.get(DatasetVersion, round_row.dataset_version_id)
    resolved_dataset_id = round_version.dataset_id if round_version else dataset_id
    items = db.scalars(
        select(ReviewQueueItem)
        .where(ReviewQueueItem.review_round_id == round_row.id)
        .order_by(ReviewQueueItem.rank)
    ).all()
    out = []
    for item in items:
        sample = db.scalar(select(DatasetSample).where(DatasetSample.id == item.sample_id))
        if not sample:
            continue
        # Defensive guard: the HITL queue must contain only samples explicitly
        # routed to the HUMAN_REVIEW decision band. Legacy/non-human pending
        # queue rows are hidden rather than exposed as review work.
        if item.queue_status == "pending" and (not sample.evidence or sample.evidence.decision_band != "human_review"):
            continue
        out.append({
            "id": sample.id,
            "priority": item.priority,
            "rank": item.rank,
            "reviewRoundId": round_row.id,
            "datasetId": resolved_dataset_id,
            "datasetVersionId": round_row.dataset_version_id,
            "reviewRound": round_row.round_number,
            "reviewRoundStatus": round_row.status,
            "candidatePoolCount": round_row.candidate_pool_count or round_row.selected_count,
            "reviewedCount": round_row.reviewed_count,
            "selectedCount": round_row.selected_count,
            "correctedCount": round_row.corrected_count,
            "keptCount": round_row.kept_count,
            "disagreedCount": round_row.disagreed_count,
            "reviewStatus": sample.review_status,
            "availableLabels": _available_labels_from_sample(sample),
            "imageUrl": f"/api/samples/{sample.id}/image" if sample.storage_path and sample.storage_path.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".jfif")) else None,
            "predictedLabel": sample.predicted_label,
            "confidence": sample.evidence.confidence if sample.evidence else 0,
            "loss": sample.evidence.loss if sample.evidence else 0,
            "uncertainty": sample.evidence.uncertainty if sample.evidence else 0,
            "suspicionScore": sample.evidence.suspicion_score if sample.evidence else 0,
            "influenceScore": sample.evidence.influence_score if sample.evidence else 0,
            "diversityScore": sample.evidence.diversity_score if sample.evidence else 0,
            "priorityReason": item.priority_reason,
        })
    return out

@router.get("/reviews")
def reviews(db: Session = Depends(get_db)):
    return [review_to_dict(r) for r in db.scalars(select(Review).order_by(Review.reviewed_at.desc())).all()]


@router.get("/review-rounds/{round_id}/summary")
def review_round_summary(round_id: str, db: Session = Depends(get_db)):
    from app.models import ReviewRound
    round_row = db.get(ReviewRound, round_id)
    if not round_row:
        raise HTTPException(404, "Review round not found")
    reviewed = round_row.reviewed_count or 0
    corrected = round_row.corrected_count or 0
    return {
        "reviewRoundId": round_row.id,
        "reviewRound": round_row.round_number,
        "status": round_row.status,
        "selectedCount": round_row.selected_count,
        "candidatePoolCount": round_row.candidate_pool_count or round_row.selected_count,
        "reviewedCount": reviewed,
        "correctedCount": corrected,
        "keptCount": round_row.kept_count,
        "disagreedCount": round_row.disagreed_count,
        "pendingCount": max(0, round_row.selected_count - reviewed),
        "correctionYield": (corrected / reviewed * 100.0) if reviewed else 0.0,
        "completionPct": (reviewed / round_row.selected_count * 100.0) if round_row.selected_count else 0.0,
    }

@router.get("/reviews/{review_id}")
def get_review(review_id: str, db: Session = Depends(get_db)):
    r = db.scalar(select(Review).where(Review.id == review_id))
    if not r: raise HTTPException(404, "Review not found")
    return review_to_dict(r)

@router.post("/reviews")
def create_review(payload: ReviewCreate, db: Session = Depends(get_db)):
    try:
        return review_to_dict(submit_review(db, payload))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

@router.post("/reviews/human-label")
def create_human_label_review(payload: HumanLabelReviewCreate, db: Session = Depends(get_db)):
    try:
        return review_to_dict(
            submit_human_label(
                db,
                payload.sampleId,
                payload.humanLabel,
                payload.reviewer,
                payload.round,
                payload.comment,
            )
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/reviews/disagree")
def create_disagree_review(payload: DisagreeReviewCreate, db: Session = Depends(get_db)):
    try:
        return review_to_dict(
            submit_disagreement(
                db,
                payload.sampleId,
                payload.reason,
                payload.comment,
                payload.reviewer,
                payload.round,
            )
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/review-rounds/{round_id}/finalize")
def finalize_round(round_id: str, db: Session = Depends(get_db)):
    try:
        return finalize_review_round(db, round_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
