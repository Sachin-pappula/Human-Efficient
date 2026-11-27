from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import DatasetSample, LabelProvenance, ModelRun, Review, ReviewQueueItem, ReviewRound
from app.schemas.common import ReviewCreate


def submit_review(db: Session, payload: ReviewCreate) -> Review:
    sample = db.scalar(select(DatasetSample).where(DatasetSample.id == payload.sampleId))
    if not sample:
        raise ValueError("Sample not found")
    if payload.decision not in {"KEEP", "CORRECT", "DISAGREE"}:
        raise ValueError("Unsupported review decision")
    if payload.oldLabel is not None and payload.oldLabel != sample.current_label:
        raise ValueError("oldLabel does not match the current sample label")
    if payload.decision == "CORRECT" and not payload.newLabel:
        raise ValueError("newLabel is required for CORRECT")

    queue_item = db.scalar(
        select(ReviewQueueItem)
        .join(ReviewRound, ReviewQueueItem.review_round_id == ReviewRound.id)
        .where(ReviewQueueItem.sample_id == sample.id)
        .where(ReviewRound.dataset_version_id == sample.dataset_version_id)
        .order_by(ReviewRound.created_at.desc(), ReviewQueueItem.rank)
        .limit(1)
    )
    round_row = db.get(ReviewRound, queue_item.review_round_id) if queue_item else None
    if not queue_item or not round_row:
        raise ValueError("This sample is not in an active review queue.")
    if round_row.status not in {"active", "pending"}:
        raise ValueError("This review round is no longer active.")
    if queue_item.queue_status != "pending":
        raise ValueError("This sample is no longer pending review.")
    if sample.review_status in {"corrected", "kept", "disagreed"}:
        raise ValueError("This sample has already been reviewed.")

    new_label = payload.newLabel if payload.decision == "CORRECT" else sample.current_label
    actual_round = round_row.round_number if round_row else payload.round
    review = Review(
        id=f"RV-{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d%H%M%S%f')}",
        sample_id=sample.id,
        reviewer=payload.reviewer,
        decision=payload.decision,
        old_label=sample.current_label,
        new_label=new_label,
        round=actual_round,
        comment=payload.comment,
    )
    db.add(review)

    old_label = sample.current_label
    if payload.decision == "CORRECT":
        sample.current_label = payload.newLabel
        sample.subgroup = payload.newLabel
        sample.review_status = "corrected"
        provenance_reason = payload.comment or "Human correction recorded."
    elif payload.decision == "KEEP":
        sample.review_status = "kept"
        provenance_reason = payload.comment or "Reviewer confirmed the current label."
    else:
        sample.review_status = "disagreed"
        provenance_reason = payload.comment or "Reviewer disagreed with the current/model-supported label decision."

    # Every decision becomes an auditable provenance event. KEEP and DISAGREE keep
    # the same old/new label because no label mutation occurred. Capture the
    # latest completed model run for this exact dataset version when available so
    # the audit trail points to the evidence that the reviewer actually saw.
    latest_model = db.scalar(
        select(ModelRun)
        .where(ModelRun.dataset_version_id == sample.dataset_version_id)
        .where(ModelRun.status == "completed")
        .order_by(ModelRun.completed_at.desc())
        .limit(1)
    )
    model_version = latest_model.version if latest_model else "Not trained"
    db.add(
        LabelProvenance(
            id=f"PV-{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d%H%M%S%f')}",
            sample_id=sample.id,
            original_label=sample.original_label,
            old_label=old_label,
            new_label=sample.current_label,
            reviewer=payload.reviewer,
            decision=payload.decision,
            reason=provenance_reason,
            round=actual_round,
            dataset_version=sample.dataset_version.version_number if sample.dataset_version else "v1",
            model_version=model_version,
        )
    )

    if queue_item:
        queue_item.queue_status = sample.review_status

    if round_row:
        # Derive workflow counters from the actual queue rows. This prevents the UI
        # round state from drifting from the selected review budget and also keeps
        # the counts correct for imported/adaptive queues.
        queue_items = db.scalars(
            select(ReviewQueueItem).where(ReviewQueueItem.review_round_id == round_row.id)
        ).all()
        round_row.selected_count = len(queue_items)
        round_row.reviewed_count = sum(
            1 for item in queue_items if item.queue_status in {"corrected", "kept", "disagreed"}
        )
        round_row.corrected_count = sum(1 for item in queue_items if item.queue_status == "corrected")
        round_row.kept_count = sum(1 for item in queue_items if item.queue_status == "kept")
        round_row.disagreed_count = sum(1 for item in queue_items if item.queue_status == "disagreed")
        round_row.status = "completed" if round_row.selected_count > 0 and round_row.reviewed_count >= round_row.selected_count else "active"

    db.commit()
    db.refresh(review)
    return review



def submit_human_label(db: Session, sample_id: str, human_label: str, reviewer: str, round_name: str = "R1", comment: str = "") -> Review:
    sample = db.scalar(select(DatasetSample).where(DatasetSample.id == sample_id))
    if not sample:
        raise ValueError("Sample not found")
    catalog_rows = db.execute(
        select(
            DatasetSample.current_label,
            DatasetSample.original_label,
            DatasetSample.predicted_label,
        ).where(DatasetSample.dataset_version_id == sample.dataset_version_id)
    ).all()
    available_labels: set[str] = set()
    for current_label, original_label, predicted_label in catalog_rows:
        for value in (current_label, original_label, predicted_label):
            if value and value not in {"unknown", "None"}:
                available_labels.add(str(value).strip())
    if human_label not in available_labels:
        raise ValueError("Selected label is not one of the dataset's available classes")
    decision = "KEEP" if human_label == sample.current_label else "CORRECT"
    payload = ReviewCreate(
        sampleId=sample_id,
        decision=decision,
        oldLabel=None,
        newLabel=human_label,
        reviewer=reviewer or "Demo Reviewer",
        round=round_name,
        comment=comment or "",
    )
    return submit_review(db, payload)


def submit_disagreement(db: Session, sample_id: str, reason: str, explanation: str, reviewer: str, round_name: str = "R1") -> Review:
    if not reason:
        raise ValueError("Disagreement reason is required")
    if not explanation or not explanation.strip():
        raise ValueError("Disagreement explanation is required")
    sample = db.scalar(select(DatasetSample).where(DatasetSample.id == sample_id))
    if not sample:
        raise ValueError("Sample not found")
    payload = ReviewCreate(
        sampleId=sample_id,
        decision="DISAGREE",
        oldLabel=None,
        newLabel=sample.current_label,
        reviewer=reviewer or "Demo Reviewer",
        round=round_name,
        comment=f"{reason}: {explanation.strip()}",
    )
    return submit_review(db, payload)
