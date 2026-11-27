from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import ClassMetric, DatasetVersion, ModelMetric, ModelRun

router = APIRouter(tags=["evaluation"])


def _json_value(value: Any, default: Any = None) -> Any:
    if value in (None, ""):
        return default
    return value


def _float(value: Any, default: float = 0.0) -> float:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value: {value!r}") from exc


def _int(value: Any, default: int = 0) -> int:
    if value in (None, ""):
        return default
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid integer value: {value!r}") from exc


def _normalise_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Accept a small, predictable JSON/CSV schema with friendly aliases."""
    model = payload.get("model") if isinstance(payload.get("model"), dict) else payload
    metrics = payload.get("metrics") if isinstance(payload.get("metrics"), dict) else payload
    per_class = payload.get("per_class") or payload.get("perClass") or []

    version = (
        model.get("version")
        or model.get("model_version")
        or payload.get("model_version")
    )
    if not version:
        raise ValueError("model version is required")

    dataset_version_id = (
        model.get("dataset_version_id")
        or payload.get("dataset_version_id")
    )
    if not dataset_version_id:
        raise ValueError("dataset_version_id is required")

    status = str(model.get("status") or payload.get("status") or "completed").lower()
    if status not in {"completed", "not_trained", "failed", "running"}:
        status = "completed"

    return {
        "id": model.get("id") or payload.get("model_id"),
        "version": str(version),
        "dataset_version_id": str(dataset_version_id),
        "parent_model_id": model.get("parent_model_id") or payload.get("parent_model_id"),
        "status": status,
        "epochs": _int(model.get("epochs") or payload.get("epochs")),
        "batch_size": _int(model.get("batch_size") or payload.get("batch_size")),
        "learning_rate": _float(model.get("learning_rate") or payload.get("learning_rate")),
        "training_time": _float(model.get("training_time") or payload.get("training_time")),
        "compute_time": _float(metrics.get("compute_time") or payload.get("compute_time")),
        "accuracy": _float(metrics.get("accuracy") or payload.get("accuracy")),
        "macro_f1": _float(metrics.get("macro_f1") or metrics.get("macroF1") or payload.get("macro_f1") or payload.get("macroF1")),
        "precision": _float(metrics.get("precision") or payload.get("precision")),
        "recall": _float(metrics.get("recall") or payload.get("recall")),
        "class_gap": _float(metrics.get("class_gap") or metrics.get("classGap") or payload.get("class_gap") or payload.get("classGap")),
        "review_effort": _int(metrics.get("review_effort") or payload.get("review_effort")),
        "confusion_matrix": metrics.get("confusion_matrix") or metrics.get("confusionMatrix") or payload.get("confusion_matrix") or payload.get("confusionMatrix") or [],
        "per_class": per_class if isinstance(per_class, list) else [],
    }


def _parse_upload(content: bytes, filename: str) -> dict[str, Any]:
    ext = Path(filename).suffix.lower()
    if ext == ".json":
        payload = json.loads(content.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Evaluation JSON must contain a top-level object.")
        return _normalise_payload(payload)
    if ext == ".csv":
        rows = list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
        if not rows:
            raise ValueError("Evaluation CSV contains no data rows.")
        return _normalise_payload(dict(rows[0]))
    raise ValueError("Evaluation artifact must be JSON or CSV.")


def _model_dict(db: Session, model: ModelRun) -> dict[str, Any]:
    metric = db.scalar(select(ModelMetric).where(ModelMetric.model_run_id == model.id))
    dataset_version = db.scalar(select(DatasetVersion).where(DatasetVersion.id == model.dataset_version_id))
    classes = db.scalars(
        select(ClassMetric).where(ClassMetric.model_run_id == model.id).order_by(ClassMetric.class_id)
    ).all()
    return {
        "id": model.id,
        "version": model.version,
        "status": model.status,
        "datasetVersionId": model.dataset_version_id,
        "datasetVersion": dataset_version.version_number if dataset_version else None,
        "parentModel": model.parent_model_id,
        "epochs": model.epochs,
        "batchSize": model.batch_size,
        "learningRate": model.learning_rate,
        "trainingTime": model.training_time,
        "accuracy": metric.accuracy if metric else 0.0,
        "macroF1": metric.macro_f1 if metric else 0.0,
        "precision": metric.precision if metric else 0.0,
        "recall": metric.recall if metric else 0.0,
        "classGap": metric.class_gap if metric else 0.0,
        "reviewEffort": metric.review_effort if metric else 0,
        "computeTime": metric.compute_time if metric else 0.0,
        "perClass": [
            {
                "classId": c.class_id,
                "className": c.class_name,
                "accuracy": c.accuracy,
                "precision": c.precision,
                "recall": c.recall,
                "f1": c.f1,
            }
            for c in classes
        ],
        "confusionMatrix": json.loads(metric.confusion_matrix) if metric and metric.confusion_matrix else [],
    }


def _evaluation_for_model(db: Session, model: ModelRun) -> dict[str, Any]:
    data = _model_dict(db, model)
    return {
        "model": {
            "id": data["id"],
            "version": data["version"],
            "status": data["status"],
            "datasetVersionId": data["datasetVersionId"],
            "datasetVersion": data["datasetVersion"],
        },
        "metrics": {
            "accuracy": data["accuracy"],
            "macroF1": data["macroF1"],
            "precision": data["precision"],
            "recall": data["recall"],
            "classGap": data["classGap"],
            "reviewEffort": data["reviewEffort"],
            "computeTime": data["computeTime"],
        },
        "perClass": data["perClass"],
        "confusionMatrix": data["confusionMatrix"],
    }


@router.get("/evaluations/latest")
def latest_evaluation(db: Session = Depends(get_db)):
    model = db.scalars(select(ModelRun).order_by(ModelRun.completed_at.desc().nullslast(), ModelRun.version.desc())).first()
    if not model:
        return {"model": None, "metrics": {}, "perClass": [], "confusionMatrix": []}
    return _evaluation_for_model(db, model)


@router.get("/evaluations/{model_id}")
def evaluation_for_model(model_id: str, db: Session = Depends(get_db)):
    model = db.scalar(select(ModelRun).where(ModelRun.id == model_id))
    if not model:
        raise HTTPException(status_code=404, detail="Model not found")
    return _evaluation_for_model(db, model)


@router.post("/evaluations/import")
async def import_evaluation(
    dataset_version_id: str = Form(...),
    model_version: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Import real evaluation output without fabricating metrics.

    Expected JSON/CSV fields include accuracy, macro_f1, precision, recall,
    class_gap and optional per_class/confusion_matrix. The supplied dataset
    version must exist. Existing model records with the same version + dataset
    version are updated rather than duplicated.
    """
    version = db.scalar(select(DatasetVersion).where(DatasetVersion.id == dataset_version_id))
    if not version:
        raise HTTPException(status_code=404, detail="Dataset version not found")

    try:
        payload = _parse_upload(await file.read(), file.filename or "evaluation.json")
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    payload["dataset_version_id"] = dataset_version_id
    payload["version"] = model_version

    existing = db.scalar(
        select(ModelRun).where(
            ModelRun.version == model_version,
            ModelRun.dataset_version_id == dataset_version_id,
        )
    )
    model = existing or ModelRun(
        id=payload.get("id") or f"model-{re.sub(r'[^a-z0-9]+', '-', model_version.lower()).strip('-')}-{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d%H%M%S')}",
        version=model_version,
        dataset_version_id=dataset_version_id,
    )
    model.status = payload["status"]
    model.parent_model_id = payload["parent_model_id"]
    model.epochs = payload["epochs"]
    model.batch_size = payload["batch_size"]
    model.learning_rate = payload["learning_rate"]
    model.training_time = payload["training_time"]
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    model.started_at = model.started_at or now
    model.completed_at = now if model.status == "completed" else None
    db.add(model)
    db.flush()

    metric = db.scalar(select(ModelMetric).where(ModelMetric.model_run_id == model.id))
    if not metric:
        metric = ModelMetric(id=f"metric-{model.id}", model_run_id=model.id)
    metric.accuracy = payload["accuracy"]
    metric.macro_f1 = payload["macro_f1"]
    metric.precision = payload["precision"]
    metric.recall = payload["recall"]
    metric.class_gap = payload["class_gap"]
    metric.review_effort = payload["review_effort"]
    metric.compute_time = payload["compute_time"]
    metric.confusion_matrix = json.dumps(payload["confusion_matrix"])
    db.add(metric)

    # Replace class metrics for this imported model so re-imports stay consistent.
    for old in db.scalars(select(ClassMetric).where(ClassMetric.model_run_id == model.id)).all():
        db.delete(old)
    db.flush()

    for idx, row in enumerate(payload["per_class"]):
        class_id = _int(row.get("class_id") if isinstance(row, dict) else None, idx)
        class_name = str((row.get("class_name") if isinstance(row, dict) else None) or (row.get("className") if isinstance(row, dict) else f"Class {idx}"))
        db.add(
            ClassMetric(
                id=f"cm-{model.id}-{class_id}",
                model_run_id=model.id,
                class_id=class_id,
                class_name=class_name,
                accuracy=_float(row.get("accuracy"), 0.0),
                precision=_float(row.get("precision"), 0.0),
                recall=_float(row.get("recall"), 0.0),
                f1=_float(row.get("f1"), 0.0),
            )
        )

    db.commit()
    db.refresh(model)
    return {"message": "Evaluation imported successfully", "model": _model_dict(db, model)}
