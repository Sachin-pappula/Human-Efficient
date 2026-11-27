import csv
import io
import zipfile
from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes.datasets import router as datasets_router
from app.api.routes.reviews import router as reviews_router
from app.api.routes.samples import router as samples_router
from app.db.session import Base, get_db
from app.models import (
    Dataset,
    DatasetSample,
    DatasetVersion,
    LabelProvenance,
    ReviewQueueItem,
    ReviewRound,
)


def _test_app():
    engine = create_engine(
        "sqlite://",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    app = FastAPI()
    app.include_router(datasets_router)
    app.include_router(reviews_router)
    app.include_router(samples_router)

    def override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    return app, SessionLocal


def _seed_review_queue(db: Session):
    dataset = Dataset(id="ds1", name="Uploaded Demo", description="", active_version_id="dv1")
    version = DatasetVersion(
        id="dv1",
        dataset_id="ds1",
        version_number="v1",
        sample_count=1,
        class_count=2,
        noise_rate=0.0,
        noise_source="not_available",
    )
    dataset.versions.append(version)
    sample = DatasetSample(
        id="s1",
        dataset_version_id="dv1",
        original_sample_id="S1",
        storage_path="/tmp/s1.jpg",
        original_label="cat",
        current_label="dog",
        predicted_label="cat",
        subgroup="dog",
        review_status="pending",
    )
    round_row = ReviewRound(
        id="rr1",
        dataset_version_id="dv1",
        round_number="R1",
        status="completed",
        selected_count=1,
        candidate_pool_count=5,
        reviewed_count=1,
        corrected_count=1,
    )
    item = ReviewQueueItem(
        id="rq1",
        review_round_id="rr1",
        sample_id="s1",
        priority="HIGH",
        rank=1,
        queue_status="corrected",
    )
    db.add_all([dataset, version, sample, round_row, item])
    db.commit()
    return dataset


def test_global_review_queue_keeps_completed_active_version_round_until_finalize():
    app, SessionLocal = _test_app()
    db = SessionLocal()
    dataset = _seed_review_queue(db)
    db.close()

    with TestClient(app) as client:
        response = client.get("/review-queue")
        assert response.status_code == 200
        rows = response.json()
        assert len(rows) == 1
        assert rows[0]["reviewRoundStatus"] == "completed"
        assert rows[0]["datasetId"] == dataset.id
        assert rows[0]["datasetVersionId"] == "dv1"

        db = SessionLocal()
        version2 = DatasetVersion(
            id="dv2",
            dataset_id="ds1",
            version_number="v2",
            sample_count=1,
            class_count=2,
            noise_rate=0.0,
            noise_source="not_available",
            parent_version_id="dv1",
        )
        db.add(version2)
        dataset = db.get(Dataset, "ds1")
        dataset.active_version_id = "dv2"
        db.commit()
        db.close()

        response_after_finalize = client.get("/review-queue")
        assert response_after_finalize.status_code == 200
        assert response_after_finalize.json() == []


def test_successor_dataset_download_includes_parent_review_provenance(tmp_path):
    app, SessionLocal = _test_app()
    db = SessionLocal()

    image_path = tmp_path / "s1.jpg"
    image_path.write_bytes(b"fake-jpeg-bytes")

    dataset = Dataset(id="ds1", name="Uploaded Demo", description="", active_version_id="dv2")
    v1 = DatasetVersion(
        id="dv1",
        dataset_id="ds1",
        version_number="v1",
        sample_count=1,
        class_count=2,
        noise_rate=0.0,
        noise_source="not_available",
    )
    v2 = DatasetVersion(
        id="dv2",
        dataset_id="ds1",
        version_number="v2",
        sample_count=1,
        class_count=2,
        noise_rate=0.0,
        noise_source="not_available",
        parent_version_id="dv1",
    )
    dataset.versions.extend([v1, v2])

    old_sample = DatasetSample(
        id="s1-v1",
        dataset_version_id="dv1",
        original_sample_id="S1",
        storage_path=str(image_path),
        original_label="cat",
        current_label="cat",
        predicted_label="dog",
        subgroup="cat",
        review_status="corrected",
    )
    new_sample = DatasetSample(
        id="s1-v2",
        dataset_version_id="dv2",
        original_sample_id="S1",
        storage_path=str(image_path),
        original_label="cat",
        current_label="dog",
        predicted_label="unknown",
        subgroup="dog",
        review_status="pending",
    )
    provenance = LabelProvenance(
        id="pv1",
        sample_id="s1-v1",
        original_label="cat",
        old_label="cat",
        new_label="dog",
        reviewer="Alice",
        decision="CORRECT",
        reason="Human visual review",
        round="R1",
        dataset_version="v1",
        model_version="ResNet-18 V1",
        timestamp=datetime(2026, 9, 21, 10, 0, 0),
    )
    db.add_all([dataset, v1, v2, old_sample, new_sample, provenance])
    db.commit()
    db.close()

    with TestClient(app) as client:
        response = client.get("/datasets/ds1/download?version_id=dv2")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/zip")

        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            names = set(archive.namelist())
            assert "labels.csv" in names
            assert "review_provenance.csv" in names
            labels = list(csv.DictReader(io.StringIO(archive.read("labels.csv").decode("utf-8"))))
            assert labels[0]["current_label"] == "dog"
            provenance_rows = list(
                csv.DictReader(io.StringIO(archive.read("review_provenance.csv").decode("utf-8")))
            )
            assert len(provenance_rows) == 1
            assert provenance_rows[0]["old_label"] == "cat"
            assert provenance_rows[0]["new_label"] == "dog"
            assert provenance_rows[0]["model_version"] == "ResNet-18 V1"


def test_human_label_and_disagree_http_endpoints_enforce_reviewer_safe_workflow():
    app, SessionLocal = _test_app()
    db = SessionLocal()
    dataset = Dataset(id="ds1", name="Uploaded Demo", description="", active_version_id="dv1")
    version = DatasetVersion(
        id="dv1", dataset_id="ds1", version_number="v1", sample_count=2, class_count=2,
        noise_rate=0.0, noise_source="not_available"
    )
    dataset.versions.append(version)
    s1 = DatasetSample(
        id="s1", dataset_version_id="dv1", original_sample_id="S1", storage_path=None,
        original_label="dog", current_label="dog", predicted_label="cat", subgroup="dog", review_status="pending"
    )
    s2 = DatasetSample(
        id="s2", dataset_version_id="dv1", original_sample_id="S2", storage_path=None,
        original_label="cat", current_label="cat", predicted_label="dog", subgroup="cat", review_status="pending"
    )
    round_row = ReviewRound(
        id="rr1", dataset_version_id="dv1", round_number="R1", status="active",
        selected_count=2, candidate_pool_count=4
    )
    db.add_all([dataset, version, s1, s2, round_row])
    db.flush()
    db.add_all([
        ReviewQueueItem(id="rq1", review_round_id="rr1", sample_id="s1", priority="HIGH", rank=1, queue_status="pending"),
        ReviewQueueItem(id="rq2", review_round_id="rr1", sample_id="s2", priority="HIGH", rank=2, queue_status="pending"),
    ])
    db.commit()
    db.close()

    with TestClient(app) as client:
        review_view = client.get("/samples/s1/review")
        assert review_view.status_code == 200
        payload = review_view.json()
        assert "currentLabel" not in payload
        assert "originalLabel" not in payload
        assert "subgroup" not in payload
        assert set(payload["availableLabels"]) == {"cat", "dog"}

        correct = client.post(
            "/reviews/human-label",
            json={"sampleId": "s1", "humanLabel": "cat", "reviewer": "Alice", "comment": "Image is cat"},
        )
        assert correct.status_code == 200
        assert correct.json()["decision"] == "CORRECT"
        assert correct.json()["oldLabel"] == "dog"
        assert correct.json()["newLabel"] == "cat"

        disagree = client.post(
            "/reviews/disagree",
            json={
                "sampleId": "s2",
                "reason": "Image is ambiguous",
                "comment": "Image needs a second reviewer",
                "reviewer": "Alice",
            },
        )
        assert disagree.status_code == 200
        assert disagree.json()["decision"] == "DISAGREE"

    db = SessionLocal()
    assert db.get(DatasetSample, "s1").current_label == "cat"
    assert db.get(DatasetSample, "s1").review_status == "corrected"
    assert db.get(DatasetSample, "s2").current_label == "cat"
    assert db.get(DatasetSample, "s2").review_status == "disagreed"
    db.close()
