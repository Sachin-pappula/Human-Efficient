from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import Dataset, DatasetSample, LabelProvenance, ModelRun, Review


def get_datasets(db: Session):
    return db.scalars(select(Dataset).order_by(Dataset.created_at.desc())).all()


def get_dataset(db: Session, dataset_id: str):
    return db.scalar(select(Dataset).where(Dataset.id == dataset_id))


def get_sample(db: Session, sample_id: str):
    return db.scalar(select(DatasetSample).where(DatasetSample.id == sample_id))


def get_reviews(db: Session):
    return db.scalars(select(Review).order_by(Review.reviewed_at.desc())).all()


def get_provenance(db: Session):
    return db.scalars(select(LabelProvenance).order_by(LabelProvenance.timestamp.desc())).all()


def get_models(db: Session):
    return db.scalars(select(ModelRun).order_by(ModelRun.completed_at.desc().nullslast())).all()
