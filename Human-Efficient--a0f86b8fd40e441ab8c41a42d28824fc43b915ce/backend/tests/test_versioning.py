from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.session import Base
from app.models import Dataset, DatasetSample, DatasetVersion, ReviewQueueItem, ReviewRound, SampleEvidence
from app.services.versioning_service import finalize_review_round


def _session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_finalize_review_round_creates_successor_version_and_resets_evidence():
    db = _session()
    dataset = Dataset(id="ds-test", name="Test", description="", active_version_id="dv1")
    version = DatasetVersion(
        id="dv1", dataset_id="ds-test", version_number="v1", sample_count=2, class_count=2, noise_rate=0.2
    )
    dataset.versions.append(version)
    s1 = DatasetSample(id="s1", dataset_version_id="dv1", original_sample_id="S1", storage_path="/tmp/a.png", original_label="a", current_label="b", predicted_label="a", subgroup="b", review_status="corrected")
    s2 = DatasetSample(id="s2", dataset_version_id="dv1", original_sample_id="S2", storage_path="/tmp/b.png", original_label="b", current_label="b", predicted_label="b", subgroup="b", review_status="kept")
    db.add_all([dataset, version, s1, s2])
    db.flush()
    db.add_all([
        SampleEvidence(sample_id="s1", confidence=0.9, loss=1.0, suspicion_score=0.8, priority="HIGH", priority_rank=1),
        SampleEvidence(sample_id="s2", confidence=0.8, loss=0.2, suspicion_score=0.2, priority="LOW", priority_rank=2),
    ])
    rr = ReviewRound(id="rr1", dataset_version_id="dv1", round_number="R1", status="active", selected_count=2, reviewed_count=2, corrected_count=1, kept_count=1, disagreed_count=0)
    db.add(rr)
    db.flush()
    db.add_all([
        ReviewQueueItem(id="rq1", review_round_id="rr1", sample_id="s1", priority="HIGH", rank=1, queue_status="corrected"),
        ReviewQueueItem(id="rq2", review_round_id="rr1", sample_id="s2", priority="LOW", rank=2, queue_status="kept"),
    ])
    db.commit()

    result = finalize_review_round(db, "rr1")
    assert result["created"] is True
    assert result["newVersion"] == "v2"
    assert dataset.active_version_id == result["newVersionId"]

    v2 = db.get(DatasetVersion, result["newVersionId"])
    assert v2.parent_version_id == "dv1"
    assert len(v2.samples) == 2
    assert {s.current_label for s in v2.samples} == {"b"}
    assert all(s.evidence.suspicion_score == 0.0 for s in v2.samples)
    assert all(s.review_status == "pending" for s in v2.samples)


def test_finalize_review_round_rejects_incomplete_round():
    db = _session()
    dataset = Dataset(id="ds-test", name="Test", description="", active_version_id="dv1")
    version = DatasetVersion(id="dv1", dataset_id="ds-test", version_number="v1", sample_count=1, class_count=1, noise_rate=0.0)
    dataset.versions.append(version)
    db.add(dataset)
    db.flush()
    rr = ReviewRound(id="rr1", dataset_version_id="dv1", round_number="R1", status="active", selected_count=2, reviewed_count=1)
    db.add(rr)
    db.commit()
    try:
        finalize_review_round(db, "rr1")
    except ValueError as exc:
        assert "not complete" in str(exc)
    else:
        raise AssertionError("Expected incomplete round error")
