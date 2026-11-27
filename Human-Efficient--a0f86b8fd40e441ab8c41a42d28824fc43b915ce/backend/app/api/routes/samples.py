from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import Dataset, DatasetSample, DatasetVersion, ModelRun
from app.services.serializers import sample_to_dict, review_sample_to_dict, _available_labels_from_sample

router = APIRouter(prefix="/samples", tags=["samples"])
IMAGE_MEDIA = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".bmp": "image/bmp", ".tif": "image/tiff", ".tiff": "image/tiff", ".gif": "image/gif", ".jfif": "image/jpeg"}


@router.get("")
def list_samples(search: str | None = None, status: str | None = None, priority: str | None = None, subgroup: str | None = None, dataset_id: str | None = None, db: Session = Depends(get_db)):
    # Suspicious Samples is a current-workspace view, not a historical dump.
    # When no dataset is explicitly selected, scope the response to the dataset
    # used by the latest completed model. This prevents prior datasets/evidence
    # from leaking into the current candidate screen. If no trained model exists,
    # fall back to the most recently created dataset.
    resolved_dataset_id = dataset_id
    if not resolved_dataset_id:
        latest_model = db.scalar(
            select(ModelRun)
            .where(ModelRun.status == "completed")
            .order_by(ModelRun.completed_at.desc().nullslast())
        )
        if latest_model:
            version_row = db.get(DatasetVersion, latest_model.dataset_version_id)
            if version_row:
                resolved_dataset_id = version_row.dataset_id
        if not resolved_dataset_id:
            latest_dataset = db.scalar(select(Dataset).order_by(Dataset.created_at.desc()))
            resolved_dataset_id = latest_dataset.id if latest_dataset else None

    stmt = select(DatasetSample).join(DatasetVersion, DatasetSample.dataset_version_id == DatasetVersion.id).order_by(DatasetSample.id)
    if resolved_dataset_id:
        stmt = stmt.where(DatasetVersion.dataset_id == resolved_dataset_id)
    # A suspicious-sample row should have actual model evidence.
    # Do not surface unscored legacy samples as zeros/unknown.
    stmt = stmt.where(DatasetSample.predicted_label.is_not(None)).where(DatasetSample.predicted_label != "unknown")
    rows = db.scalars(stmt).all()

    # Rank the CURRENT scored dataset by descending suspicion. The
    # database priority_rank is intentionally reserved for the human review
    # queue, so it can legitimately remain zero for non-selected candidates.
    rows.sort(
        key=lambda row: (
            float(row.evidence.suspicion_score or 0.0) if row.evidence else 0.0,
            float(row.evidence.loss or 0.0) if row.evidence else 0.0,
            float(row.evidence.uncertainty or 0.0) if row.evidence else 0.0,
            row.id,
        ),
        reverse=True,
    )

    out = [sample_to_dict(x) for x in rows]
    for rank, item in enumerate(out, start=1):
        item["rank"] = rank
    if search:
        term = search.lower()
        out = [x for x in out if term in x["id"].lower() or term in x["currentLabel"].lower()]
    if status and status != "all":
        out = [x for x in out if x["reviewStatus"] == status]
    if priority and priority != "all":
        out = [x for x in out if x["priority"] == priority]
    if subgroup and subgroup != "all":
        out = [x for x in out if x["subgroup"] == subgroup]
    return out


@router.get("/{sample_id}/image")
def get_sample_image(sample_id: str, db: Session = Depends(get_db)):
    sample = db.scalar(select(DatasetSample).where(DatasetSample.id == sample_id))
    if not sample or not sample.storage_path:
        raise HTTPException(404, "Sample image not found")
    path = Path(sample.storage_path).resolve()
    if not path.exists() or not path.is_file() or path.suffix.lower() not in IMAGE_MEDIA:
        raise HTTPException(404, "Sample image not found")
    return FileResponse(path, media_type=IMAGE_MEDIA[path.suffix.lower()])


@router.get("/{sample_id}")
def get_sample(sample_id: str, db: Session = Depends(get_db)):
    sample = db.scalar(select(DatasetSample).where(DatasetSample.id == sample_id))
    if not sample:
        raise HTTPException(404, "Sample not found")
    return sample_to_dict(sample)


@router.get("/{sample_id}/review")
def get_review_sample(sample_id: str, db: Session = Depends(get_db)):
    sample = db.scalar(select(DatasetSample).where(DatasetSample.id == sample_id))
    if not sample:
        raise HTTPException(404, "Sample not found")
    rows = db.execute(
        select(
            DatasetSample.current_label,
            DatasetSample.original_label,
            DatasetSample.predicted_label,
        ).where(DatasetSample.dataset_version_id == sample.dataset_version_id)
    ).all()
    labels: set[str] = set()
    for current_label, original_label, predicted_label in rows:
        for value in (current_label, original_label, predicted_label):
            if value and value not in {"unknown", "None"}:
                labels.add(str(value).strip())
    labels = sorted(label for label in labels if label)
    if len(labels) < 2:
        raise HTTPException(422, "The dataset does not contain at least two distinct class labels for human review.")
    return review_sample_to_dict(sample, labels)
