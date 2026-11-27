from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import Base
from app.models import Dataset, DatasetSample, DatasetVersion, ReviewQueueItem, ReviewRound, SampleEvidence
from app.services.seed_service import reconcile_human_review_routing


def _db():
    engine = create_engine("sqlite://", future=True, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


def test_monitor_samples_never_remain_pending_human_review():
    engine, SessionLocal = _db()
    db = SessionLocal()
    ds = Dataset(id="ds1", name="routing", description="")
    dv = DatasetVersion(id="dv1", dataset_id="ds1", version_number="v1", sample_count=2, class_count=2, noise_rate=0.0, noise_source="not_available")
    ds.versions.append(dv)
    db.add(ds)
    db.flush()
    monitor = DatasetSample(id="s-monitor", dataset_version_id="dv1", original_sample_id="1", storage_path=None, original_label="cat", current_label="cat", predicted_label="cat", subgroup="cat", review_status="pending")
    human = DatasetSample(id="s-human", dataset_version_id="dv1", original_sample_id="2", storage_path=None, original_label="dog", current_label="dog", predicted_label="cat", subgroup="dog", review_status="not_selected")
    db.add_all([monitor, human])
    db.flush()
    db.add_all([
        SampleEvidence(sample_id="s-monitor", decision_band="monitor", suspicion_score=0.32),
        SampleEvidence(sample_id="s-human", decision_band="human_review", suspicion_score=0.88),
    ])
    rr = ReviewRound(id="rr1", dataset_version_id="dv1", round_number="R1", status="active", selected_count=2, candidate_pool_count=2)
    db.add(rr)
    db.flush()
    db.add_all([
        ReviewQueueItem(id="q-monitor", review_round_id="rr1", sample_id="s-monitor", priority="low", rank=1, queue_status="pending"),
        ReviewQueueItem(id="q-human", review_round_id="rr1", sample_id="s-human", priority="high", rank=2, queue_status="pending"),
    ])
    db.commit()

    reconcile_human_review_routing(db)

    assert db.get(DatasetSample, "s-monitor").review_status == "monitor"
    assert db.get(ReviewQueueItem, "q-monitor").queue_status == "excluded"
    assert db.get(DatasetSample, "s-human").review_status == "pending"
    assert db.get(ReviewQueueItem, "q-human").queue_status == "pending"
    refreshed = db.get(ReviewRound, "rr1")
    assert refreshed.selected_count == 1
    assert refreshed.reviewed_count == 0
    assert refreshed.status == "active"

    db.close()
    engine.dispose()


def test_monitor_without_queue_item_is_not_pending():
    engine, SessionLocal = _db()
    db = SessionLocal()
    ds = Dataset(id="ds2", name="routing2", description="")
    dv = DatasetVersion(id="dv2", dataset_id="ds2", version_number="v1", sample_count=1, class_count=1, noise_rate=0.0, noise_source="not_available")
    ds.versions.append(dv)
    db.add(ds)
    db.flush()
    monitor = DatasetSample(
        id="s-monitor-no-queue",
        dataset_version_id="dv2",
        original_sample_id="1",
        storage_path=None,
        original_label="cat",
        current_label="cat",
        predicted_label="cat",
        subgroup="cat",
        review_status="pending",
    )
    db.add(monitor)
    db.flush()
    db.add(SampleEvidence(sample_id="s-monitor-no-queue", decision_band="monitor", suspicion_score=0.31))
    db.commit()

    reconcile_human_review_routing(db)

    assert db.get(DatasetSample, "s-monitor-no-queue").review_status == "monitor"
    assert db.query(ReviewQueueItem).count() == 0
    db.close()
    engine.dispose()
