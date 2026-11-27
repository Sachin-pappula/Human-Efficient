from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes.compatibility import router as compatibility_router
from app.api.routes.samples import router as samples_router
from app.api.routes.model_training import router as model_training_router
from app.db.session import Base, get_db
from app.models import Dataset, DatasetClassCatalog, DatasetSample, DatasetVersion, ModelClassCatalog, ModelMetric, ModelRun, LabelProvenance
from app.services.compatibility_service import analyse_dataset_compatibility, confirm_mapping
from app.services.versioning_service import finalize_review_round
from app.models import ReviewRound


def _db():
    engine = create_engine("sqlite://", future=True, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)



def test_suspicious_samples_defaults_to_latest_completed_model_dataset_and_hides_unscored_history():
    engine, SessionLocal = _db()
    db = SessionLocal()
    old_ds = Dataset(id="old", name="old", description="", created_at=None)
    old_dv = DatasetVersion(id="oldv", dataset_id="old", version_number="v1", sample_count=1, class_count=1, noise_rate=0.0, noise_source="not_available")
    old_ds.versions.append(old_dv)
    current_ds = Dataset(id="current", name="current", description="", created_at=None)
    current_dv = DatasetVersion(id="currentv", dataset_id="current", version_number="v1", sample_count=2, class_count=2, noise_rate=0.0, noise_source="not_available")
    current_ds.versions.append(current_dv)
    db.add_all([old_ds, current_ds])
    db.add(ModelRun(id="m-current", version="Model V31", dataset_version_id="currentv", status="completed"))
    db.flush()
    db.add_all([
        DatasetSample(id="old-s1", dataset_version_id="oldv", original_sample_id="1", storage_path=None, original_label="airplane", current_label="airplane", predicted_label="unknown", subgroup="airplane", review_status="pending"),
        DatasetSample(id="cur-s1", dataset_version_id="currentv", original_sample_id="1", storage_path=None, original_label="cat", current_label="cat", predicted_label="cat", subgroup="cat", review_status="pending"),
        DatasetSample(id="cur-s2", dataset_version_id="currentv", original_sample_id="2", storage_path=None, original_label="dog", current_label="dog", predicted_label="dog", subgroup="dog", review_status="pending"),
    ])
    db.commit()

    app = FastAPI()
    app.include_router(samples_router)
    app.dependency_overrides[get_db] = lambda: SessionLocal()
    with TestClient(app) as client:
        response = client.get("/samples")
        assert response.status_code == 200
        rows = response.json()
        assert {row["id"] for row in rows} == {"cur-s1", "cur-s2"}
        assert {row["datasetId"] for row in rows} == {"current"}
    db.close()
    engine.dispose()

def test_dataset_compatibility_detects_new_and_possible_mapping():
    engine, SessionLocal = _db()
    db = SessionLocal()
    ds = Dataset(id="ds1", name="new-data", description="", active_version_id="dv1")
    dv = DatasetVersion(id="dv1", dataset_id="ds1", version_number="v1", sample_count=4, class_count=3, noise_rate=0.0, noise_source="not_available")
    ds.versions.append(dv)
    db.add(ModelRun(id="m1", version="Model V1", dataset_version_id="dv1", status="completed", model_path=None))
    db.flush()
    for idx, name in enumerate(["cat", "dog", "automobile"]):
        db.add(ModelClassCatalog(id=f"c{idx}", model_run_id="m1", class_id=idx, class_name=name, source="dataset"))
    db.add_all([
        DatasetSample(id="s1", dataset_version_id="dv1", original_sample_id="1", storage_path=None, original_label="cat", current_label="cat", predicted_label="unknown", subgroup="cat", review_status="pending"),
        DatasetSample(id="s2", dataset_version_id="dv1", original_sample_id="2", storage_path=None, original_label="dog", current_label="dog", predicted_label="unknown", subgroup="dog", review_status="pending"),
        DatasetSample(id="s3", dataset_version_id="dv1", original_sample_id="3", storage_path=None, original_label="car", current_label="car", predicted_label="unknown", subgroup="car", review_status="pending"),
        DatasetSample(id="s4", dataset_version_id="dv1", original_sample_id="4", storage_path=None, original_label="horse", current_label="horse", predicted_label="unknown", subgroup="horse", review_status="pending"),
    ])
    db.add(ds)
    db.commit()

    result = analyse_dataset_compatibility(db, "ds1")
    assert result["classCount"] == 4
    assert {x["name"] for x in result["knownClasses"]} == {"cat", "dog"}
    assert any(x["source"] == "car" and x["target"] == "automobile" for x in result["possibleMappings"])
    assert any(x["name"] == "horse" for x in result["newClasses"])
    db.close()
    engine.dispose()


def test_class_mapping_confirmation_is_persisted():
    engine, SessionLocal = _db()
    db = SessionLocal()
    ds = Dataset(id="ds1", name="data", description="", active_version_id="dv1")
    dv = DatasetVersion(id="dv1", dataset_id="ds1", version_number="v1", sample_count=1, class_count=1, noise_rate=0.0, noise_source="not_available")
    ds.versions.append(dv)
    db.add(ds)
    db.add(DatasetClassCatalog(id="dcc1", dataset_version_id="dv1", class_name="car", sample_count=1, match_class_name="automobile", match_type="semantic_candidate", mapping_status="pending_confirmation"))
    db.commit()
    result = confirm_mapping(db, "dv1", "car", "automobile", "confirm", "Alice")
    assert result["status"] == "confirmed"
    row = db.query(DatasetClassCatalog).filter_by(dataset_version_id="dv1", class_name="car").one()
    assert row.mapping_status == "confirmed"
    assert row.match_class_name == "automobile"
    db.close()
    engine.dispose()


def test_confirmed_class_mapping_normalizes_samples_and_records_provenance():
    engine, SessionLocal = _db()
    db = SessionLocal()
    ds = Dataset(id="ds1", name="mapped-data", description="", active_version_id="dv1")
    dv = DatasetVersion(id="dv1", dataset_id="ds1", version_number="v1", sample_count=2, class_count=2, noise_rate=0.0, noise_source="not_available")
    ds.versions.append(dv)
    samples = [
        DatasetSample(id="s1", dataset_version_id="dv1", original_sample_id="1", storage_path=None, original_label="car", current_label="car", predicted_label="unknown", subgroup="car", review_status="pending"),
        DatasetSample(id="s2", dataset_version_id="dv1", original_sample_id="2", storage_path=None, original_label="dog", current_label="dog", predicted_label="unknown", subgroup="dog", review_status="pending"),
    ]
    db.add(ds)
    db.add_all(samples)
    db.add(DatasetClassCatalog(id="dcc1", dataset_version_id="dv1", class_name="car", sample_count=1, match_class_name="automobile", match_type="semantic_candidate", mapping_status="pending_confirmation"))
    db.commit()

    result = confirm_mapping(db, "dv1", "car", "automobile", "confirm", "Alice")
    assert result["status"] == "confirmed"
    assert result["normalizedSamples"] == 1
    assert db.get(DatasetSample, "s1").current_label == "automobile"
    assert db.get(DatasetSample, "s1").original_label == "car"
    prov = db.query(LabelProvenance).filter_by(sample_id="s1", decision="CLASS_MAPPING").one()
    assert prov.old_label == "car" and prov.new_label == "automobile"
    assert db.get(DatasetVersion, "dv1").class_count == 2
    db.close()
    engine.dispose()


def test_classification_metrics_exclude_parent_only_classes_from_current_dataset_metrics():
    from app.ml.image_classifier import _classification_metrics

    result = _classification_metrics(
        targets=[0, 0],
        preds=[2, 0],
        labels=["cat", "dog", "horse"],
        evaluation_labels=["cat", "dog"],
    )
    assert result["metric_labels"] == ["cat", "dog"]
    assert len(result["confusion_matrix"]) == 2
    assert len(result["confusion_matrix"][0]) == 2
    assert result["per_class_accuracy"] == [0.5, 0.0]


def test_empty_human_queue_can_create_successor_version():
    engine, SessionLocal = _db()
    db = SessionLocal()
    ds = Dataset(id="ds1", name="cleaned", description="", active_version_id="dv1")
    dv = DatasetVersion(id="dv1", dataset_id="ds1", version_number="v1", sample_count=2, class_count=2, noise_rate=0.0, noise_source="not_available")
    ds.versions.append(dv)
    db.add_all([
        DatasetSample(id="s1", dataset_version_id="dv1", original_sample_id="1", storage_path=None, original_label="cat", current_label="cat", predicted_label="cat", subgroup="cat", review_status="auto_corrected"),
        DatasetSample(id="s2", dataset_version_id="dv1", original_sample_id="2", storage_path=None, original_label="dog", current_label="dog", predicted_label="dog", subgroup="dog", review_status="auto_kept"),
        ReviewRound(id="rr1", dataset_version_id="dv1", round_number="R1", status="completed", selected_count=0, candidate_pool_count=0, reviewed_count=0),
        ds,
    ])
    db.commit()
    result = finalize_review_round(db, "rr1")
    assert result["created"] is True
    assert result["newVersion"] == "v2"
    assert ds.active_version_id == result["newVersionId"]
    db.close()
    engine.dispose()


def test_model_class_endpoint_exposes_registry():
    engine, SessionLocal = _db()
    db = SessionLocal()
    db.add(ModelRun(id="m1", version="Model V1", dataset_version_id="dv1", status="completed"))
    db.flush()
    db.add_all([
        ModelClassCatalog(id="c0", model_run_id="m1", class_id=0, class_name="cat"),
        ModelClassCatalog(id="c1", model_run_id="m1", class_id=1, class_name="dog"),
    ])
    db.add(Dataset(id="ds1", name="data", description="", active_version_id="dv1"))
    db.add(DatasetVersion(id="dv1", dataset_id="ds1", version_number="v1", sample_count=1, class_count=2, noise_rate=0.0, noise_source="not_available"))
    db.commit()

    app = FastAPI()
    app.include_router(model_training_router)
    app.include_router(compatibility_router)
    app.dependency_overrides[get_db] = lambda: SessionLocal()
    with TestClient(app) as client:
        response = client.get("/models/m1/classes")
        assert response.status_code == 200
        assert [item["name"] for item in response.json()["classes"]] == ["cat", "dog"]
    db.close()
    engine.dispose()


def test_noise_evidence_requires_multiple_strong_signals():
    from app.ml.image_classifier import build_noise_evidence

    records = [
        {"sample_id": "s1", "image_path": "unused", "label": "cat"},
        {"sample_id": "s2", "image_path": "unused", "label": "bottle"},
    ]
    payload = {
        "status": "completed",
        "scores": {
            "s1": {
                "sample_id": "s1", "predicted_label": "bottle", "confidence": 0.99,
                "loss": 4.0, "uncertainty": 0.01, "top_margin": 0.80,
                "prediction_source": "out_of_fold", "oof_fold": 1,
            },
            "s2": {
                "sample_id": "s2", "predicted_label": "bottle", "confidence": 0.96,
                "loss": 0.10, "uncertainty": 0.04, "top_margin": 0.70,
                "prediction_source": "out_of_fold", "oof_fold": 2,
            },
        },
    }
    rows = build_noise_evidence(records, payload, {"s1": 1.0, "s2": 1.0})
    by_id = {row["sample_id"]: row for row in rows}
    assert by_id["s1"]["decision_band"] == "auto_correct_candidate"
    assert by_id["s1"]["suspicion_score"] >= 0.65
    assert by_id["s2"]["decision_band"] in {"safe", "monitor", "human_review"}


def test_training_pipeline_auto_correction_recheck_and_zero_human_queue(tmp_path, monkeypatch):
    import app.api.routes.model_training as route

    engine, SessionLocal = _db()
    db = SessionLocal()
    dataset = Dataset(id="ds1", name="auto-clean", description="", active_version_id="dv1")
    version = DatasetVersion(id="dv1", dataset_id="ds1", version_number="v1", sample_count=4, class_count=2, noise_rate=0.0, noise_source="not_available")
    dataset.versions.append(version)
    samples = [
        DatasetSample(id="s1", dataset_version_id="dv1", original_sample_id="1", storage_path=str(tmp_path / "s1.jpg"), original_label="cat", current_label="cat", predicted_label="unknown", subgroup="cat", review_status="pending"),
        DatasetSample(id="s2", dataset_version_id="dv1", original_sample_id="2", storage_path=str(tmp_path / "s2.jpg"), original_label="bottle", current_label="bottle", predicted_label="unknown", subgroup="bottle", review_status="pending"),
        DatasetSample(id="s3", dataset_version_id="dv1", original_sample_id="3", storage_path=str(tmp_path / "s3.jpg"), original_label="cat", current_label="cat", predicted_label="unknown", subgroup="cat", review_status="pending"),
        DatasetSample(id="s4", dataset_version_id="dv1", original_sample_id="4", storage_path=str(tmp_path / "s4.jpg"), original_label="cat", current_label="cat", predicted_label="unknown", subgroup="cat", review_status="pending"),
    ]
    for sample in samples:
        Path(sample.storage_path).write_bytes(b"x")
    db.add(dataset)
    db.add_all(samples)
    db.commit()

    model_path = tmp_path / "model.pt"
    model_path.write_bytes(b"checkpoint")
    monkeypatch.setattr(route, "_latest_completed_model", lambda db: None)
    monkeypatch.setattr(route, "train_classifier", lambda *args, **kwargs: {
        "device": "cpu", "model_path": str(model_path), "labels": ["bottle", "cat"], "dataset_labels": ["bottle", "cat"],
        "training_time": 1.0, "metrics": {"accuracy": 0.75, "macro_f1": 0.7, "precision": 0.7, "recall": 0.7, "class_gap": 0.2, "confusion_matrix": [[1, 1], [0, 2]], "per_class_accuracy": [0.5, 1.0]},
        "history": [], "train_samples": 4, "validation_samples": 0, "pretrained": False,
    })

    def fake_oof(records, **kwargs):
        return {
            "status": "completed", "prediction_source": "out_of_fold", "folds": 2, "reason": "test",
            "scores": {
                "s1": {"sample_id": "s1", "predicted_label": "cat", "confidence": 0.95, "loss": 0.1, "uncertainty": 0.05, "top_margin": 0.8, "prediction_source": "out_of_fold", "oof_fold": 1},
                "s2": {"sample_id": "s2", "predicted_label": "bottle", "confidence": 0.95, "loss": 0.1, "uncertainty": 0.05, "top_margin": 0.8, "prediction_source": "out_of_fold", "oof_fold": 1},
                "s3": {"sample_id": "s3", "predicted_label": "cat", "confidence": 0.95, "loss": 0.1, "uncertainty": 0.05, "top_margin": 0.8, "prediction_source": "out_of_fold", "oof_fold": 2},
                "s4": {"sample_id": "s4", "predicted_label": "bottle", "confidence": 0.99, "loss": 4.0, "uncertainty": 0.01, "top_margin": 0.8, "prediction_source": "out_of_fold", "oof_fold": 2},
            },
        }

    monkeypatch.setattr(route, "generate_oof_scores", fake_oof)
    monkeypatch.setattr(route, "compute_neighbor_support", lambda records, **kwargs: {r["sample_id"]: 1.0 for r in records})
    monkeypatch.setattr(route, "recheck_auto_corrections", lambda records, corrections, **kwargs: {item["sample_id"]: {"status": "confirmed", "prediction": item["predicted_label"], "confidence": 0.93, "neighborSupport": 1.0, "reason": "recheck confirmed"} for item in corrections})

    result = route.train_model("ds1", epochs=1, batch_size=2, learning_rate=0.001, db=db)
    assert result["training"]["automaticCorrections"] == 1
    assert result["training"]["humanReviewRequired"] == 0

    corrected = db.get(DatasetSample, "s4")
    assert corrected.current_label == "bottle"
    assert corrected.review_status == "auto_corrected"
    provenance = db.query(LabelProvenance).filter_by(sample_id="s4").one()
    assert provenance.decision == "AUTO_CORRECT"
    round_row = db.query(ReviewRound).filter_by(dataset_version_id="dv1").order_by(ReviewRound.created_at.desc()).first()
    assert round_row.selected_count == 0
    db.close()
    engine.dispose()
