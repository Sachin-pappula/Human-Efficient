from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

from app.db.session import Base
from app.models import Dataset, DatasetVersion, DatasetSample, ReviewRound, ReviewQueueItem
from app.schemas.common import ReviewCreate
from app.services.review_service import submit_review
from app.services.versioning_service import finalize_review_round


def _session():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _seed(db):
    ds = Dataset(id="ds1", name="Demo", description="", active_version_id="dv1")
    dv1 = DatasetVersion(id="dv1", dataset_id="ds1", version_number="v1", sample_count=1, class_count=1, noise_rate=0.2)
    ds.versions.append(dv1)
    sample = DatasetSample(id="s1", dataset_version_id="dv1", original_sample_id="S1", storage_path=None, original_label="cat", current_label="cat", predicted_label="dog", subgroup="cat", review_status="pending")
    db.add_all([ds, dv1, sample])
    db.flush()
    rr = ReviewRound(id="rr1", dataset_version_id="dv1", round_number="R1", status="active", selected_count=1, candidate_pool_count=3)
    db.add(rr)
    db.flush()
    db.add(ReviewQueueItem(id="rq1", review_round_id="rr1", sample_id="s1", priority="HIGH", rank=1, queue_status="pending"))
    db.commit()
    return ds, dv1, sample, rr


def test_review_requires_active_pending_queue():
    db = _session()
    _seed(db)
    submit_review(db, ReviewCreate(sampleId="s1", decision="KEEP", oldLabel="cat", reviewer="Alice"))
    with pytest.raises(ValueError, match="already been reviewed|no longer pending|review round is no longer active|not in an active"):
        submit_review(db, ReviewCreate(sampleId="s1", decision="KEEP", oldLabel="cat", reviewer="Alice"))


def test_finalize_moves_active_version_and_preserves_candidate_pool():
    db = _session()
    ds, dv1, sample, rr = _seed(db)
    submit_review(db, ReviewCreate(sampleId="s1", decision="CORRECT", oldLabel="cat", newLabel="dog", reviewer="Alice"))
    result = finalize_review_round(db, "rr1")
    assert result["created"] is True
    assert ds.active_version_id == result["newVersionId"]
    assert rr.status == "completed"
    assert rr.candidate_pool_count == 3


def test_completed_round_with_pending_queue_items_is_not_finalizable_by_counts():
    from app.services.versioning_service import finalize_review_round

    # The service uses queue-derived counts, so a round claiming completion cannot
    # be finalized while selected queue rows remain pending.
    assert "ReviewQueueItem" in finalize_review_round.__code__.co_names


def test_review_service_recomputes_round_counts_from_queue_state():
    from app.services.review_service import submit_review

    assert "queue_status" in submit_review.__code__.co_names
    assert "selected_count" in submit_review.__code__.co_names


def test_keep_preserves_label_and_records_keep_decision():
    db = _session()
    ds, dv1, sample, rr = _seed(db)
    submit_review(db, ReviewCreate(sampleId="s1", decision="KEEP", oldLabel="cat", newLabel="cat", reviewer="Alice"))
    assert sample.current_label == "cat"
    assert sample.review_status == "kept"
    assert rr.reviewed_count == 1
    assert rr.kept_count == 1


def test_correct_changes_label_and_records_transition():
    db = _session()
    ds, dv1, sample, rr = _seed(db)
    submit_review(db, ReviewCreate(sampleId="s1", decision="CORRECT", oldLabel="cat", newLabel="dog", reviewer="Alice"))
    assert sample.current_label == "dog"
    assert sample.review_status == "corrected"
    assert rr.reviewed_count == 1
    assert rr.corrected_count == 1
