from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Dataset,
    DatasetSample,
    DatasetVersion,
    ProcessingJob,
    ReviewQueueItem,
    ReviewRound,
    SampleEvidence,
)


def _next_version_number(db: Session, dataset_id: str) -> str:
    versions = db.scalars(
        select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id)
    ).all()
    max_number = 0
    for version in versions:
        match = re.match(r"^v(\d+)$", str(version.version_number))
        if match:
            max_number = max(max_number, int(match.group(1)))
    return f"v{max_number + 1}"


def finalize_review_round(db: Session, round_id: str) -> dict:
    round_row = db.get(ReviewRound, round_id)
    if not round_row:
        raise ValueError("Review round not found")

    if round_row.status == "superseded":
        raise ValueError("This review round has already been superseded.")

    queue_items = db.scalars(
        select(ReviewQueueItem).where(ReviewQueueItem.review_round_id == round_row.id)
    ).all()
    queue_selected = len(queue_items)
    queue_reviewed = sum(
        1 for item in queue_items if item.queue_status in {"corrected", "kept", "disagreed"}
    )
    if queue_selected > 0:
        round_row.selected_count = queue_selected
        round_row.reviewed_count = queue_reviewed
        round_row.corrected_count = sum(1 for item in queue_items if item.queue_status == "corrected")
        round_row.kept_count = sum(1 for item in queue_items if item.queue_status == "kept")
        round_row.disagreed_count = sum(1 for item in queue_items if item.queue_status == "disagreed")

    if round_row.selected_count < 0:
        raise ValueError("Invalid review round selection count.")

    # V31 may resolve every sample automatically. An empty human queue is a valid
    # outcome when all labels were safely retained or conservatively auto-corrected.
    if round_row.selected_count > 0 and round_row.reviewed_count < round_row.selected_count:
        raise ValueError(
            f"Review round is not complete: {round_row.reviewed_count} of {round_row.selected_count} samples reviewed."
        )

    round_row.status = "completed"

    source_version = db.get(DatasetVersion, round_row.dataset_version_id)
    if not source_version:
        raise ValueError("Source dataset version not found")

    dataset = db.get(Dataset, source_version.dataset_id)
    if not dataset:
        raise ValueError("Dataset not found")

    # Do not create the same successor version twice.
    active_version = db.get(DatasetVersion, dataset.active_version_id) if dataset.active_version_id else None
    if active_version and active_version.parent_version_id == source_version.id:
        return {
            "datasetId": dataset.id,
            "sourceVersion": source_version.version_number,
            "newVersion": active_version.version_number,
            "newVersionId": active_version.id,
            "created": False,
            "message": "A successor dataset version already exists for this review round.",
        }

    version_number = _next_version_number(db, dataset.id)
    new_version_id = f"dv-{uuid.uuid4().hex[:20]}"
    new_version = DatasetVersion(
        id=new_version_id,
        dataset_id=dataset.id,
        version_number=version_number,
        sample_count=len(source_version.samples),
        class_count=len({s.current_label for s in source_version.samples if s.current_label}),
        noise_rate=source_version.noise_rate,
        noise_source=source_version.noise_source,
        created_by="human-review" if round_row.selected_count > 0 else "automatic-cleaning",
        parent_version_id=source_version.id,
        created_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )
    db.add(new_version)
    db.flush()

    new_samples: list[DatasetSample] = []
    for index, old_sample in enumerate(source_version.samples, start=1):
        new_sample_id = f"{dataset.id}-{version_number}-s{index:06d}"
        new_sample = DatasetSample(
            id=new_sample_id,
            dataset_version_id=new_version.id,
            original_sample_id=old_sample.original_sample_id,
            storage_path=old_sample.storage_path,
            original_label=old_sample.original_label,
            current_label=old_sample.current_label,
            dataset_split=old_sample.dataset_split or "unspecified",
            predicted_label="unknown",
            subgroup=old_sample.current_label or "unknown",
            review_status="pending",
        )
        db.add(new_sample)
        new_samples.append(new_sample)

    db.flush()

    # Evidence from the previous model is deliberately not carried into the new version.
    # V2/V3 model evidence is only valid after a new model run/artifact import.
    for sample in new_samples:
        db.add(
            SampleEvidence(
                sample_id=sample.id,
                confidence=0.0,
                loss=0.0,
                uncertainty=0.0,
                suspicion_score=0.0,
                influence_score=0.0,
                diversity_score=0.0,
                priority="unscored",
                priority_rank=0,
                selection_reason="Awaiting new model evidence for this dataset version",
            )
        )

    round_row.status = "completed"
    dataset.active_version_id = new_version.id
    dataset.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)

    db.add(
        ProcessingJob(
            id=f"job-{uuid.uuid4().hex[:20]}",
            dataset_id=dataset.id,
            job_type="dataset_version_created",
            status="completed",
            progress=100,
            started_at=datetime.now(timezone.utc).replace(tzinfo=None),
            completed_at=datetime.now(timezone.utc).replace(tzinfo=None),
            error_message=(f"Created {version_number} from completed review round {round_row.round_number}." if round_row.selected_count > 0 else f"Created {version_number} after automatic cleaning with no human-review queue items."),
        )
    )

    # Any old queue items remain as history; no deletion is performed.
    # The new version starts without a review queue until new evidence is provided.

    db.commit()
    db.refresh(new_version)

    return {
        "datasetId": dataset.id,
        "sourceVersion": source_version.version_number,
        "newVersion": new_version.version_number,
        "newVersionId": new_version.id,
        "sampleCount": new_version.sample_count,
        "classCount": new_version.class_count,
        "created": True,
        "reviewRound": round_row.round_number,
        "message": f"Created {new_version.version_number} from completed review round {round_row.round_number}. New model evidence is required before another review round.",
    }
