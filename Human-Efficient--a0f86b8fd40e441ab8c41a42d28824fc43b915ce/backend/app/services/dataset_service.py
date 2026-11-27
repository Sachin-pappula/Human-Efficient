from datetime import datetime, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models import Dataset, DatasetVersion, ProcessingJob
from app.schemas.common import DatasetCreate


def create_dataset(db: Session, payload: DatasetCreate, noise_source: str = "not_available") -> Dataset:
    dataset_id = f"ds-{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d%H%M%S%f')}"
    version_id = f"dv-{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d%H%M%S%f')}"
    version = DatasetVersion(
        id=version_id,
        dataset_id=dataset_id,
        version_number="v1",
        sample_count=payload.samples,
        class_count=payload.classes,
        noise_rate=payload.noise_rate,
        noise_source=noise_source,
        created_by="system",
    )
    dataset = Dataset(id=dataset_id, name=payload.name, description=payload.description, dataset_type=payload.dataset_type, active_version_id=version_id)
    dataset.versions.append(version)
    db.add(dataset)
    job = ProcessingJob(id=f"job-{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d%H%M%S%f')}", dataset_id=dataset_id, job_type="dataset_validation", status="completed", progress=100, started_at=datetime.now(timezone.utc).replace(tzinfo=None), completed_at=datetime.now(timezone.utc).replace(tzinfo=None))
    db.add(job)
    db.commit()
    db.refresh(dataset)
    return dataset
