from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db.session import Base
from app.models import Dataset, DatasetSample, DatasetVersion, ReviewQueueItem, ReviewRound, LabelProvenance
from app.schemas.common import ReviewCreate
from app.services.review_service import submit_review


def _session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _seed_sample(db):
    dataset = Dataset(id="ds1", name="Test", description="", active_version_id="dv1")
    version = DatasetVersion(id="dv1", dataset_id="ds1", version_number="v1", sample_count=1, class_count=1, noise_rate=0.2)
    dataset.versions.append(version)
    sample = DatasetSample(
        id="s1", dataset_version_id="dv1", original_sample_id="S1", storage_path="/tmp/a.png",
        original_label="cat", current_label="cat", predicted_label="cat", subgroup="cat", review_status="pending"
    )
    db.add_all([dataset, version, sample])
    db.flush()
    round_row = ReviewRound(id="rr1", dataset_version_id="dv1", round_number="R1", status="active", selected_count=1, reviewed_count=0)
    db.add(round_row)
    db.flush()
    db.add(ReviewQueueItem(id="rq1", review_round_id="rr1", sample_id="s1", priority="HIGH", rank=1, queue_status="pending"))
    db.commit()


def test_keep_creates_provenance_audit_event():
    db = _session()
    _seed_sample(db)
    submit_review(db, ReviewCreate(sampleId="s1", decision="KEEP", oldLabel="cat", reviewer="Alice", comment="Looks correct"))
    p = db.scalar(select(LabelProvenance).where(LabelProvenance.sample_id == "s1"))
    assert p is not None
    assert p.decision == "KEEP"
    assert p.old_label == "cat"
    assert p.new_label == "cat"
    assert p.reviewer == "Alice"


def test_disagree_creates_provenance_audit_event_without_changing_label():
    db = _session()
    _seed_sample(db)
    submit_review(db, ReviewCreate(sampleId="s1", decision="DISAGREE", oldLabel="cat", reviewer="Bob", comment="Need another reviewer"))
    p = db.scalar(select(LabelProvenance).where(LabelProvenance.sample_id == "s1"))
    assert p is not None
    assert p.decision == "DISAGREE"
    assert p.old_label == "cat"
    assert p.new_label == "cat"
