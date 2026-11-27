from collections import Counter
import csv
import io
import zipfile
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import Dataset, DatasetSample, DatasetVersion, ProcessingJob, ReviewRound, SampleEvidence, LabelProvenance
from app.schemas.common import DatasetCreate
from app.services.dataset_service import create_dataset
from app.services.serializers import sample_to_dict

router = APIRouter(prefix="/datasets", tags=["datasets"])


def _noise_percent(value: float | None) -> float:
    return round((value or 0.0) * 100.0, 2)


def _class_distribution(version) -> list[dict]:
    if not version:
        return []
    counts = Counter(sample.subgroup for sample in version.samples if sample.subgroup)
    reviewed = Counter(sample.subgroup for sample in version.samples if sample.subgroup and sample.review_status in {"corrected", "kept", "disagreed"})
    return [
        {"className": class_name, "count": counts[class_name], "reviewed": reviewed[class_name]}
        for class_name in sorted(counts)
    ]


def _processing_history(db: Session, version) -> list[dict]:
    if not version:
        return []

    jobs = db.scalars(
        select(ProcessingJob)
        .where(ProcessingJob.dataset_id == version.dataset_id)
        .order_by(ProcessingJob.started_at.asc())
    ).all()
    history: list[dict] = []
    seen_types: set[str] = set()
    for job in jobs:
        if job.job_type in seen_types:
            continue
        seen_types.add(job.job_type)
        label_map = {
            "dataset_validation": "Validation",
            "candidate_scoring": "Candidate scoring",
            "dataset_version_created": "Dataset version created",
        }
        label = label_map.get(job.job_type, job.job_type.replace('_', ' ').title())
        status = "done" if job.status == "completed" else job.status
        detail = f"{label} completed" if status == "done" else (job.error_message or f"{label} is {job.status}")
        history.append({"label": label, "status": status, "detail": detail})

    evidence_count = db.scalar(
        select(func.count(SampleEvidence.sample_id))
        .join(DatasetSample, SampleEvidence.sample_id == DatasetSample.id)
        .where(DatasetSample.dataset_version_id == version.id)
        .where((SampleEvidence.confidence != 0) | (SampleEvidence.loss != 0) | (SampleEvidence.uncertainty != 0) | (SampleEvidence.suspicion_score != 0) | (SampleEvidence.influence_score != 0) | (SampleEvidence.diversity_score != 0))
    ) or 0
    if not any(item["label"] == "Candidate scoring" for item in history):
        history.append({
            "label": "Candidate scoring",
            "status": "done" if evidence_count else "pending",
            "detail": "Model evidence available" if evidence_count else "Awaiting model evidence",
        })

    round_row = db.scalar(select(ReviewRound).where(ReviewRound.dataset_version_id == version.id).order_by(ReviewRound.created_at.desc()))
    if round_row:
        status = "done" if round_row.status == "completed" else round_row.status
        history.append({
            "label": f"Review round {round_row.round_number}",
            "status": status,
            "detail": f"{round_row.reviewed_count} reviewed / {round_row.selected_count} selected",
        })
    else:
        history.append({"label": "Review round", "status": "not_started", "detail": "No human-review round has been created yet"})
    return history


@router.get("")
def list_datasets(db: Session = Depends(get_db)):
    datasets = db.scalars(select(Dataset).order_by(Dataset.created_at.desc())).all()
    rows = []
    for d in datasets:
        current = db.get(DatasetVersion, d.active_version_id) if d.active_version_id else (d.versions[-1] if d.versions else None)
        rows.append({
            "id": d.id,
            "name": d.name,
            "description": d.description,
            "datasetType": d.dataset_type,
            "version": current.version_number if current else "v1",
            "activeVersionId": current.id if current else None,
            "samples": current.sample_count if current else 0,
            "classes": current.class_count if current else 0,
            "noiseRate": _noise_percent(current.noise_rate) if current and current.noise_source != "not_available" else None,
            "noiseEstimated": bool(current and current.noise_source != "not_available"),
            "noiseSource": current.noise_source if current else "not_available",
            "status": "ready",
            "model": "ResNet-18 V1" if d.id == "ds-cifar10" else "Pending",
            "created": d.created_at.date().isoformat(),
        })
    return rows


@router.post("")
def create(payload: DatasetCreate, db: Session = Depends(get_db)):
    d = create_dataset(db, payload)
    return {
        "id": d.id,
        "name": d.name,
        "version": "v1",
        "samples": payload.samples,
        "classes": payload.classes,
        "noiseRate": _noise_percent(payload.noise_rate),
        "status": "processing",
        "model": "Pending",
        "created": d.created_at.date().isoformat(),
        "description": d.description,
    }



def _download_version(db: Session, dataset: Dataset, version: DatasetVersion) -> StreamingResponse:
    """Create a complete corrected image dataset ZIP for a dataset version.

    The ZIP contains every image in the selected version, a labels.csv manifest,
    review_provenance.csv, and a README describing exactly what was exported.
    """
    if dataset.dataset_type.lower() != "image":
        raise HTTPException(400, "Dataset download currently supports image datasets only.")

    samples = db.scalars(
        select(DatasetSample)
        .where(DatasetSample.dataset_version_id == version.id)
        .order_by(DatasetSample.id)
    ).all()
    if not samples:
        raise HTTPException(404, "This dataset version contains no sample images to download.")

    # Provenance rows are attached to the version in which the human review
    # happened. A corrected successor version therefore needs the provenance
    # history from its entire parent chain, not only rows attached to the current
    # version (which normally has no new review rows yet).
    lineage_version_ids: list[str] = []
    lineage_cursor = version
    while lineage_cursor:
        lineage_version_ids.append(lineage_cursor.id)
        if not lineage_cursor.parent_version_id:
            break
        lineage_cursor = db.get(DatasetVersion, lineage_cursor.parent_version_id)

    provenance = db.scalars(
        select(LabelProvenance)
        .join(DatasetSample, LabelProvenance.sample_id == DatasetSample.id)
        .where(DatasetSample.dataset_version_id.in_(lineage_version_ids))
        .order_by(LabelProvenance.timestamp.asc())
    ).all()

    archive_buffer = io.BytesIO()
    used_names: set[str] = set()
    label_rows: list[dict[str, str]] = []

    with zipfile.ZipFile(archive_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for index, sample in enumerate(samples, start=1):
            if not sample.storage_path:
                continue
            image_path = Path(sample.storage_path).resolve()
            if not image_path.is_file():
                continue
            suffix = image_path.suffix.lower()
            if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".jfif"}:
                continue
            base = f"{sample.id}{suffix}"
            name = base
            counter = 2
            while name in used_names:
                name = f"{sample.id}_{counter}{suffix}"
                counter += 1
            used_names.add(name)
            archive_name = f"images/{name}"
            archive.write(image_path, arcname=archive_name)
            label_rows.append({
                "sample_id": sample.original_sample_id,
                "image_file": archive_name,
                "current_label": sample.current_label,
                "original_label": sample.original_label,
            })

        if not label_rows:
            raise HTTPException(404, "No readable image files were found in this dataset version.")

        labels_buffer = io.StringIO()
        writer = csv.DictWriter(labels_buffer, fieldnames=["sample_id", "image_file", "current_label", "original_label"])
        writer.writeheader()
        writer.writerows(label_rows)
        archive.writestr("labels.csv", labels_buffer.getvalue().encode("utf-8"))

        provenance_buffer = io.StringIO()
        provenance_writer = csv.DictWriter(
            provenance_buffer,
            fieldnames=["sample_id", "original_label", "old_label", "new_label", "reviewer", "decision", "reason", "round", "dataset_version", "model_version", "timestamp"],
        )
        provenance_writer.writeheader()
        for item in provenance:
            provenance_writer.writerow({
                "sample_id": item.sample_id,
                "original_label": item.original_label,
                "old_label": item.old_label,
                "new_label": item.new_label,
                "reviewer": item.reviewer,
                "decision": item.decision,
                "reason": item.reason,
                "round": item.round,
                "dataset_version": item.dataset_version,
                "model_version": item.model_version,
                "timestamp": item.timestamp.isoformat(timespec="seconds"),
            })
        archive.writestr("review_provenance.csv", provenance_buffer.getvalue().encode("utf-8"))

        readme = (
            f"Human-Efficient Noisy Training-Data Cleaning and Relabelling Platform\n"
            f"Dataset: {dataset.name}\n"
            f"Dataset ID: {dataset.id}\n"
            f"Version: {version.version_number}\n"
            f"Samples exported: {len(label_rows)}\n"
            f"Classes: {len({row['current_label'] for row in label_rows})}\n"
            f"This archive contains the complete selected dataset version.\n"
            f"current_label is the label stored in the exported version after any completed human review round.\n"
            f"original_label is the label carried from the source dataset.\n"
            f"The review_provenance.csv file records human-review transitions and decisions where available.\n"
        )
        archive.writestr("README.txt", readme.encode("utf-8"))

    archive_buffer.seek(0)
    safe_name = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in dataset.name).strip("_") or dataset.id
    filename = f"{safe_name}_{version.version_number}_cleaned.zip"
    return StreamingResponse(
        archive_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

@router.get("/{dataset_id}/download")
def download_dataset(dataset_id: str, version_id: str | None = None, db: Session = Depends(get_db)):
    dataset = db.scalar(select(Dataset).where(Dataset.id == dataset_id))
    if not dataset:
        raise HTTPException(404, "Dataset not found")
    version = db.get(DatasetVersion, version_id) if version_id else (db.get(DatasetVersion, dataset.active_version_id) if dataset.active_version_id else None)
    if not version or version.dataset_id != dataset.id:
        raise HTTPException(404, "Dataset version not found")
    return _download_version(db, dataset, version)


@router.get("/{dataset_id}")
def get_dataset(dataset_id: str, db: Session = Depends(get_db)):
    d = db.scalar(select(Dataset).where(Dataset.id == dataset_id))
    if not d:
        raise HTTPException(404, "Dataset not found")

    version = db.get(DatasetVersion, d.active_version_id) if d.active_version_id else (d.versions[-1] if d.versions else None)
    versions = [
        {
            "id": v.id,
            "version": v.version_number,
            "samples": v.sample_count,
            "classes": v.class_count,
            "noiseRate": _noise_percent(v.noise_rate) if v.noise_source != "not_available" else None,
            "noiseEstimated": v.noise_source != "not_available",
            "noiseSource": v.noise_source,
            "created": v.created_at.date().isoformat(),
            "parent": v.parent_version_id,
            "note": "Seeded research record" if d.id == "ds-cifar10" else "",
        }
        for v in d.versions
    ]

    latest_round = None
    if version:
        latest_round = db.scalar(
            select(ReviewRound)
            .where(ReviewRound.dataset_version_id == version.id)
            .order_by(ReviewRound.created_at.desc())
        )

    review_summary = None
    if latest_round:
        review_summary = {
            "reviewRoundId": latest_round.id,
            "reviewRound": latest_round.round_number,
            "status": latest_round.status,
            "candidatePoolCount": latest_round.candidate_pool_count or latest_round.selected_count,
            "selectedCount": latest_round.selected_count,
            "reviewedCount": latest_round.reviewed_count,
            "correctedCount": latest_round.corrected_count,
            "keptCount": latest_round.kept_count,
            "disagreedCount": latest_round.disagreed_count,
            "pendingCount": max(0, latest_round.selected_count - latest_round.reviewed_count),
            "completionPct": (latest_round.reviewed_count / latest_round.selected_count * 100.0) if latest_round.selected_count else 0.0,
            "correctionYield": (latest_round.corrected_count / latest_round.reviewed_count * 100.0) if latest_round.reviewed_count else 0.0,
        }

    return {
        "id": d.id,
        "name": d.name,
        "description": d.description,
        "datasetType": d.dataset_type,
        "activeVersion": d.active_version_id,
        "version": version.version_number if version else "v1",
        "samples": version.sample_count if version else 0,
        "classes": version.class_count if version else 0,
        "noiseRate": _noise_percent(version.noise_rate) if version and version.noise_source != "not_available" else None,
        "noiseEstimated": bool(version and version.noise_source != "not_available"),
        "noiseSource": version.noise_source if version else "not_available",
        "status": "ready",
        "model": "ResNet-18 V1" if d.id == "ds-cifar10" else "Pending",
        "created": d.created_at.date().isoformat(),
        "versions": versions,
        "classDistribution": _class_distribution(version),
        "samplePreview": [sample_to_dict(sample) for sample in (version.samples[:12] if version else [])],
        "processingHistory": _processing_history(db, version),
        "isSeededDemo": d.id == "ds-cifar10",
        "reviewRound": latest_round.round_number if latest_round else None,
        "reviewRoundId": latest_round.id if latest_round else None,
        "reviewSummary": review_summary,
    }
