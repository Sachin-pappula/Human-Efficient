from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.routes.evidence import _adaptive_select, recommended_review_budget
from app.core.config import get_settings
from app.db.session import get_db
from app.models import (
    AutomaticCorrection,
    ClassMetric,
    Dataset,
    DatasetClassCatalog,
    DatasetSample,
    DatasetVersion,
    ModelClassCatalog,
    ModelMetric,
    ModelRun,
    ProcessingJob,
    ReviewQueueItem,
    ReviewRound,
    SampleEvidence,
    LabelProvenance,
)
from app.ml.image_classifier import (
    build_noise_evidence,
    compute_neighbor_support,
    generate_oof_scores,
    predict_image,
    recheck_auto_corrections,
    train_classifier,
)
from app.services.compatibility_service import get_model_class_catalog
from app.services.serializers import model_to_dict

router = APIRouter(prefix="/models", tags=["model-training"])
SUPPORTED_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".jfif"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _image_records(db: Session, version_id: str) -> list[dict[str, str]]:
    rows = db.scalars(
        select(DatasetSample)
        .where(DatasetSample.dataset_version_id == version_id)
        .order_by(DatasetSample.id)
    ).all()
    records: list[dict[str, str]] = []
    for row in rows:
        if not row.storage_path:
            continue
        # Generic dataset split handling: never train the supervised noise-cleaning
        # model on explicit validation/test/prediction splits. Unspecified images
        # remain eligible for datasets that do not declare splits.
        if (row.dataset_split or "unspecified").lower() in {"validation", "test", "predict"}:
            continue
        path = Path(row.storage_path).resolve()
        if path.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES or not path.is_file():
            continue
        records.append({"sample_id": row.id, "image_path": str(path), "label": row.current_label})
    return records


def _safe_model_root() -> Path:
    settings = get_settings()
    root = Path(settings.upload_dir).resolve().parent / "models"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _latest_completed_model(db: Session) -> ModelRun | None:
    return db.scalar(
        select(ModelRun)
        .where(ModelRun.status == "completed")
        .order_by(ModelRun.completed_at.desc().nullslast(), ModelRun.started_at.desc().nullslast())
    )


def _persist_class_catalog(
    db: Session,
    run: ModelRun,
    labels: list[str],
    *,
    dataset_labels: list[str],
    parent_labels: list[str],
) -> None:
    dataset_label_set = set(dataset_labels)
    parent_label_set = set(parent_labels)
    for class_id, class_name in enumerate(labels):
        source = "dataset" if class_name in dataset_label_set else "parent_preserved" if class_name in parent_label_set else "expanded"
        db.add(
            ModelClassCatalog(
                id=f"mcc-{uuid4().hex[:20]}",
                model_run_id=run.id,
                class_id=class_id,
                class_name=class_name,
                source=source,
            )
        )


def _apply_oof_evidence(
    db: Session,
    samples: list[DatasetSample],
    evidence_rows: list[dict],
) -> None:
    by_id = {row["sample_id"]: row for row in evidence_rows}
    for sample in samples:
        score = by_id.get(sample.id)
        if score is None:
            continue
        sample.predicted_label = score["predicted_label"]
        evidence = sample.evidence
        if evidence is None:
            evidence = SampleEvidence(sample_id=sample.id)
            db.add(evidence)
            db.flush()
            sample.evidence = evidence
        evidence.confidence = float(score.get("confidence", 0.0))
        evidence.loss = float(score.get("loss", 0.0))
        evidence.uncertainty = float(score.get("uncertainty", 0.0))
        evidence.suspicion_score = float(score.get("suspicion_score", 0.0))
        evidence.top_margin = float(score.get("top_margin", 0.0))
        evidence.neighbor_support = float(score.get("neighbor_support", 0.0))
        evidence.prediction_source = str(score.get("prediction_source", "training_set"))
        evidence.oof_fold = score.get("oof_fold")
        evidence.decision_band = str(score.get("decision_band", "human_review"))
        evidence.priority = str(score.get("priority", "medium"))
        evidence.priority_rank = 0
        evidence.selection_reason = str(score.get("selection_reason", ""))
        evidence.influence_score = float(evidence.influence_score or 0.0)
        evidence.diversity_score = float(evidence.diversity_score or 0.0)


def _create_or_replace_round(
    db: Session,
    dataset: Dataset,
    version: DatasetVersion,
    eligible: list[DatasetSample],
    review_budget: int | None = None,
) -> ReviewRound:
    for old in db.scalars(
        select(ReviewRound).where(ReviewRound.dataset_version_id == version.id, ReviewRound.status.in_(["active", "pending"]))
    ).all():
        old.status = "superseded"

    existing_rounds = db.scalars(select(ReviewRound).where(ReviewRound.dataset_version_id == version.id)).all()
    max_round = 0
    for item in existing_rounds:
        try:
            max_round = max(max_round, int(str(item.round_number).lstrip("R")))
        except (ValueError, TypeError):
            continue

    if not eligible:
        budget = 0
    elif review_budget is not None:
        budget = min(len(eligible), max(1, int(review_budget)))
    else:
        budget = min(len(eligible), recommended_review_budget(len(eligible)))
    round_row = ReviewRound(
        id=f"clean-rr-{uuid4().hex[:24]}",
        dataset_version_id=version.id,
        round_number=f"R{max_round + 1}",
        status="active",
        selected_count=budget,
        candidate_pool_count=len(eligible),
        reviewed_count=0,
        corrected_count=0,
        kept_count=0,
        disagreed_count=0,
    )
    db.add(round_row)
    db.flush()

    selected = sorted(eligible, key=lambda sample: float(sample.evidence.suspicion_score or 0.0), reverse=True)[:budget]
    for rank, sample in enumerate(selected, start=1):
        sample.review_status = "pending"
        sample.evidence.priority_rank = rank
        sample.evidence.priority = "high" if rank <= max(1, int(budget * 0.25)) else "medium"
        sample.evidence.selection_reason = "Unresolved high-risk case after automatic correction re-check"
        db.add(
            ReviewQueueItem(
                id=f"clean-rq-{uuid4().hex[:24]}",
                review_round_id=round_row.id,
                sample_id=sample.id,
                priority=sample.evidence.priority,
                rank=rank,
                queue_status="pending",
                priority_reason=sample.evidence.selection_reason,
            )
        )
    return round_row


def _update_training_job(db: Session, job_id: str, *, progress: int | None = None, status: str | None = None, error: str | None = None) -> None:
    job = db.get(ProcessingJob, job_id)
    if not job:
        return
    if progress is not None:
        job.progress = max(0, min(100, int(progress)))
    if status is not None:
        job.status = status
    if error is not None:
        job.error_message = error
    if status == "running" and job.started_at is None:
        job.started_at = _utcnow()
    if status in {"completed", "failed"}:
        job.completed_at = _utcnow()
    db.commit()


@router.get("/training-progress/{dataset_id}")
def training_progress(dataset_id: str, db: Session = Depends(get_db)):
    job = db.scalar(
        select(ProcessingJob)
        .where(ProcessingJob.dataset_id == dataset_id, ProcessingJob.job_type == "model_training")
        .order_by(ProcessingJob.started_at.desc().nullslast())
    )
    if not job:
        return {"status": "idle", "progress": 0, "message": "No training job is running."}
    return {
        "jobId": job.id,
        "status": job.status,
        "progress": int(job.progress or 0),
        "error": job.error_message or "",
        "startedAt": job.started_at.isoformat() if job.started_at else None,
        "completedAt": job.completed_at.isoformat() if job.completed_at else None,
    }


@router.post("/train/{dataset_id}")
def train_model(
    dataset_id: str,
    epochs: int = Form(3),
    batch_size: int = Form(16),
    learning_rate: float = Form(0.001),
    review_budget: int | None = Form(None),
    db: Session = Depends(get_db),
):
    if epochs < 1 or epochs > 20:
        raise HTTPException(400, "Epochs must be between 1 and 20.")
    if batch_size < 1 or batch_size > 128:
        raise HTTPException(400, "Batch size must be between 1 and 128.")
    if learning_rate <= 0 or learning_rate > 0.1:
        raise HTTPException(400, "Learning rate must be greater than 0 and at most 0.1.")
    # Keep direct Python calls/tests backward-compatible: FastAPI supplies a
    # Form(None) object when the optional field is omitted outside request parsing.
    if not isinstance(review_budget, int):
        review_budget = None
    if review_budget is not None and (review_budget < 1 or review_budget > 1_000_000):
        raise HTTPException(400, "Review budget must be between 1 and 1,000,000, or left blank for automatic selection.")

    dataset = db.scalar(select(Dataset).where(Dataset.id == dataset_id))
    if not dataset or not dataset.active_version_id:
        raise HTTPException(404, "Dataset or active dataset version not found")
    version = db.get(DatasetVersion, dataset.active_version_id)
    if not version:
        raise HTTPException(404, "Active dataset version not found")
    pending_mappings = db.scalars(
        select(DatasetClassCatalog)
        .where(DatasetClassCatalog.dataset_version_id == version.id, DatasetClassCatalog.mapping_status == "pending_confirmation")
    ).all()
    if pending_mappings:
        names = ", ".join(row.class_name for row in pending_mappings[:6])
        raise HTTPException(409, f"Class mapping confirmation is required before training. Confirm or reject: {names}")
    if (dataset.dataset_type or "image").lower() != "image":
        raise HTTPException(400, "This training workflow currently requires an image dataset.")

    records = _image_records(db, version.id)
    if len(records) < 2:
        raise HTTPException(400, "The active dataset has fewer than 2 usable labeled images.")
    dataset_labels = sorted({r["label"] for r in records if r.get("label")})
    if len(dataset_labels) < 2:
        raise HTTPException(400, "The active dataset needs at least 2 distinct classes for training.")

    parent_model = _latest_completed_model(db)
    parent_labels: list[str] = []
    if parent_model:
        _parent, parent_labels = get_model_class_catalog(db, parent_model.id)
    model_labels = sorted(set(parent_labels).union(dataset_labels)) if parent_labels else dataset_labels
    new_classes = sorted(set(dataset_labels) - set(parent_labels)) if parent_labels else dataset_labels

    run_id = f"model-{uuid4().hex[:12]}"
    model_version = f"ResNet-18 V{uuid4().hex[:4]} {version.version_number}"
    run = ModelRun(
        id=run_id,
        version=model_version,
        dataset_version_id=version.id,
        parent_model_id=parent_model.id if parent_model else None,
        status="training",
        epochs=int(epochs),
        batch_size=int(batch_size),
        learning_rate=float(learning_rate),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    training_job_id = f"training-job-{uuid4().hex[:20]}"
    training_job = ProcessingJob(
        id=training_job_id,
        dataset_id=dataset.id,
        job_type="model_training",
        status="running",
        progress=0,
        started_at=_utcnow(),
        error_message="",
    )
    db.add(training_job)
    db.commit()

    try:
        started = _utcnow()
        result = train_classifier(
            records,
            _safe_model_root() / run_id,
            model_version,
            epochs=run.epochs,
            batch_size=run.batch_size,
            learning_rate=run.learning_rate,
            label_catalog=model_labels,
            parent_model_path=parent_model.model_path if parent_model else None,
            progress_callback=lambda value: _update_training_job(db, training_job_id, progress=value, status="running"),
        )
        _update_training_job(db, training_job_id, progress=75, status="running")
        run.status = "completed"
        run.training_time = float(result["training_time"])
        run.model_path = str(Path(result["model_path"]).resolve())
        run.completed_at = _utcnow()
        run.started_at = started
        db.flush()
        _persist_class_catalog(
            db,
            run,
            result["labels"],
            dataset_labels=result.get("dataset_labels", dataset_labels),
            parent_labels=parent_labels,
        )

        metric = ModelMetric(
            id=f"metric-{uuid4().hex[:12]}",
            model_run_id=run.id,
            accuracy=result["metrics"]["accuracy"],
            macro_f1=result["metrics"]["macro_f1"],
            precision=result["metrics"]["precision"],
            recall=result["metrics"]["recall"],
            class_gap=result["metrics"]["class_gap"],
            review_effort=0,
            compute_time=result["training_time"],
            confusion_matrix=json.dumps(result["metrics"]["confusion_matrix"]),
        )
        db.add(metric)
        metric_labels = list(result["metrics"].get("metric_labels", dataset_labels))
        model_label_to_idx = {label: idx for idx, label in enumerate(result["labels"])}
        for metric_idx, label in enumerate(metric_labels):
            class_idx = model_label_to_idx.get(label, metric_idx)
            accuracy = result["metrics"]["per_class_accuracy"][metric_idx] if metric_idx < len(result["metrics"]["per_class_accuracy"]) else 0.0
            db.add(
                ClassMetric(
                    id=f"classmetric-{uuid4().hex[:12]}",
                    model_run_id=run.id,
                    class_id=class_idx,
                    class_name=label,
                    accuracy=accuracy,
                    precision=0.0,
                    recall=0.0,
                    f1=0.0,
                )
            )
        db.flush()

        samples = db.scalars(
            select(DatasetSample).options(joinedload(DatasetSample.evidence)).where(DatasetSample.dataset_version_id == version.id)
        ).all()

        # Primary noise-detection evidence is always out-of-fold when the class
        # counts permit it. Training-set predictions are retained only as an explicit fallback.
        _update_training_job(db, training_job_id, progress=80, status="running")
        oof_payload = generate_oof_scores(records, epochs=min(3, run.epochs), batch_size=run.batch_size, learning_rate=run.learning_rate)
        target_labels = {sample_id: row.get("predicted_label", "") for sample_id, row in oof_payload.get("scores", {}).items()}
        neighbour_support = compute_neighbor_support(records, target_labels=target_labels)
        evidence_rows = build_noise_evidence(records, oof_payload, neighbour_support)
        _apply_oof_evidence(db, samples, evidence_rows)

        # Route each scored sample according to its decision band. Only samples
        # that reach the explicit HUMAN_REVIEW band are eligible for the human
        # queue. Monitor/safe cases must never appear as pending human work.
        for sample in samples:
            band = sample.evidence.decision_band if sample.evidence else "monitor"
            if band == "safe":
                sample.review_status = "not_required"
            elif band == "monitor":
                sample.review_status = "monitor"
            elif band == "auto_correct_candidate":
                sample.review_status = "auto_pending"
            elif band == "human_review":
                sample.review_status = "not_selected"

        auto_candidates = [
            row for row in evidence_rows
            if row.get("decision_band") == "auto_correct_candidate"
        ]
        _update_training_job(db, training_job_id, progress=88, status="running")
        recheck = recheck_auto_corrections(records, auto_candidates, epochs=2, batch_size=run.batch_size, learning_rate=run.learning_rate) if auto_candidates else {}

        confirmed_auto = []
        unresolved = []
        evidence_by_id = {row["sample_id"]: row for row in evidence_rows}
        for candidate in auto_candidates:
            sample = next((s for s in samples if s.id == candidate["sample_id"]), None)
            if sample is None:
                continue
            result_recheck = recheck.get(sample.id, {"status": "needs_human"})
            correction = AutomaticCorrection(
                id=f"auto-{uuid4().hex[:20]}",
                sample_id=sample.id,
                dataset_version_id=version.id,
                model_run_id=run.id,
                old_label=sample.current_label,
                proposed_label=candidate["predicted_label"],
                final_label=candidate["predicted_label"] if result_recheck.get("status") == "confirmed" else None,
                status="confirmed" if result_recheck.get("status") == "confirmed" else "needs_human",
                confidence=float(candidate["confidence"]),
                suspicion_score=float(candidate["suspicion_score"]),
                neighbor_support=float(candidate["neighbor_support"]),
                recheck_prediction=result_recheck.get("prediction"),
                recheck_confidence=float(result_recheck.get("confidence", 0.0)),
                reason=(candidate["selection_reason"] + ". " + str(result_recheck.get("reason", ""))).strip(),
            )
            db.add(correction)
            if result_recheck.get("status") == "confirmed":
                old_label = sample.current_label
                sample.current_label = candidate["predicted_label"]
                sample.predicted_label = candidate["predicted_label"]
                sample.review_status = "auto_corrected"
                evidence = sample.evidence
                if evidence:
                    evidence.decision_band = "auto_corrected"
                    evidence.selection_reason = "High-confidence automatic correction confirmed by post-correction out-of-fold recheck"
                db.add(
                    LabelProvenance(
                        id=f"prov-auto-{uuid4().hex[:20]}",
                        sample_id=sample.id,
                        original_label=sample.original_label,
                        old_label=old_label,
                        new_label=candidate["predicted_label"],
                        reviewer="system",
                        decision="AUTO_CORRECT",
                        reason=correction.reason,
                        round="AUTO",
                        dataset_version=version.version_number,
                        model_version=run.version,
                    )
                )
                confirmed_auto.append(correction)
            else:
                unresolved.append(sample)
                sample.review_status = "not_selected"
                if sample.evidence:
                    sample.evidence.decision_band = "human_review"
                    sample.evidence.priority = "high"
                    sample.evidence.selection_reason = (
                        candidate.get("selection_reason", "High-confidence correction could not be confirmed; human review required")
                        + ". Post-correction re-check remained unresolved."
                    )

        # Only explicit HUMAN_REVIEW samples are eligible for the human queue.
        # Do not route generic high-suspicion/monitor samples into HITL merely
        # because their numeric suspicion score crossed an implementation threshold.
        high_risk = [
            sample for sample in samples
            if sample.id not in {c.sample_id for c in confirmed_auto}
            and sample.evidence is not None
            and sample.evidence.decision_band == "human_review"
        ]
        _update_training_job(db, training_job_id, progress=94, status="running")
        round_row = _create_or_replace_round(db, dataset, version, high_risk, review_budget=review_budget)
        if round_row.selected_count == 0:
            round_row.status = "completed"
            round_row.reviewed_count = 0
        db.add(
            ProcessingJob(
                id=f"noise-job-{uuid4().hex[:20]}",
                dataset_id=dataset.id,
                job_type="oof_noise_scoring",
                status="completed",
                progress=100,
                started_at=started,
                completed_at=_utcnow(),
                error_message="",
            )
        )
        db.commit()
        _update_training_job(db, training_job_id, progress=100, status="completed")
        db.refresh(run)
        metric_row = db.scalar(select(ModelMetric).where(ModelMetric.model_run_id == run.id))
        auto_confirmed_count = len(confirmed_auto)
        human_queue_count = round_row.selected_count
        return {
            "model": model_to_dict(run, metric_row, version.version_number),
            "training": {
                "device": result["device"],
                "pretrained": result["pretrained"],
                "trainSamples": result["train_samples"],
                "validationSamples": result["validation_samples"],
                "scoredSamples": len(records),
                "classes": result["labels"],
                "datasetClasses": dataset_labels,
                "newClasses": new_classes,
                "epochs": run.epochs,
                "trainingTime": result["training_time"],
                "reviewRound": round_row.round_number,
                "reviewBudget": human_queue_count,
                "candidatePool": round_row.candidate_pool_count,
                "automaticCorrections": auto_confirmed_count,
                "humanReviewRequired": human_queue_count,
                "oof": {
                    "status": oof_payload.get("status"),
                    "folds": oof_payload.get("folds", 0),
                    "reason": oof_payload.get("reason", ""),
                },
                "note": (
                    "The model learned the dataset classes from multiple examples. "
                    "Noise detection used out-of-fold evidence where class counts allowed it. "
                    "Only unresolved high-risk samples enter the human queue; high-confidence automatic corrections are re-checked before being applied."
                ),
            },
        }
    except Exception as exc:
        db.rollback()
        try:
            _update_training_job(db, training_job_id, progress=100, status="failed", error=str(exc))
        except Exception:
            db.rollback()
        try:
            failed = db.get(ModelRun, run_id)
            if failed:
                failed.status = "failed"
                failed.completed_at = _utcnow()
                db.commit()
        except Exception:
            db.rollback()
        raise HTTPException(status_code=500, detail=f"Model training failed: {type(exc).__name__}: {exc}") from exc


@router.get("/{model_id}/classes")
def model_classes(model_id: str, db: Session = Depends(get_db)):
    run = db.get(ModelRun, model_id)
    if not run:
        raise HTTPException(404, "Model not found")
    rows = db.scalars(select(ModelClassCatalog).where(ModelClassCatalog.model_run_id == model_id).order_by(ModelClassCatalog.class_id)).all()
    return {
        "modelId": model_id,
        "modelVersion": run.version,
        "datasetVersionId": run.dataset_version_id,
        "classes": [{"id": row.class_id, "name": row.class_name, "source": row.source} for row in rows],
    }


@router.get("/{model_id}/automatic-corrections")
def automatic_corrections(model_id: str, db: Session = Depends(get_db)):
    rows = db.scalars(select(AutomaticCorrection).where(AutomaticCorrection.model_run_id == model_id).order_by(AutomaticCorrection.created_at.desc())).all()
    return [
        {
            "id": row.id,
            "sampleId": row.sample_id,
            "oldLabel": row.old_label,
            "proposedLabel": row.proposed_label,
            "finalLabel": row.final_label,
            "status": row.status,
            "confidence": row.confidence,
            "suspicionScore": row.suspicion_score,
            "neighborSupport": row.neighbor_support,
            "recheckPrediction": row.recheck_prediction,
            "recheckConfidence": row.recheck_confidence,
            "reason": row.reason,
            "createdAt": row.created_at.isoformat(timespec="seconds"),
            "resolvedAt": row.resolved_at.isoformat(timespec="seconds") if row.resolved_at else None,
        }
        for row in rows
    ]


@router.post("/{model_id}/recheck-auto-corrections")
def recheck_model_corrections(model_id: str, db: Session = Depends(get_db)):
    run = db.get(ModelRun, model_id)
    if not run or run.status != "completed":
        raise HTTPException(404, "Completed model not found")
    version = db.get(DatasetVersion, run.dataset_version_id)
    if not version:
        raise HTTPException(404, "Dataset version not found")
    records = _image_records(db, version.id)
    corrections = db.scalars(select(AutomaticCorrection).where(AutomaticCorrection.model_run_id == model_id, AutomaticCorrection.status == "needs_human")).all()
    payload = [
        {"sample_id": c.sample_id, "proposed_label": c.proposed_label, "old_label": c.old_label, "confidence": c.confidence, "suspicion_score": c.suspicion_score, "neighbor_support": c.neighbor_support}
        for c in corrections
    ]
    results = recheck_auto_corrections(records, payload, epochs=2, batch_size=run.batch_size, learning_rate=run.learning_rate)
    for c in corrections:
        item = results.get(c.sample_id, {})
        c.recheck_prediction = item.get("prediction")
        c.recheck_confidence = float(item.get("confidence", 0.0))
        if item.get("status") == "confirmed":
            sample = db.get(DatasetSample, c.sample_id)
            if sample:
                sample.current_label = c.proposed_label
                sample.predicted_label = c.proposed_label
                sample.review_status = "auto_corrected"
                c.final_label = c.proposed_label
                c.status = "confirmed"
                c.resolved_at = _utcnow()
                db.add(
                    LabelProvenance(
                        id=f"prov-auto-{uuid4().hex[:20]}",
                        sample_id=sample.id,
                        original_label=sample.original_label,
                        old_label=c.old_label,
                        new_label=c.proposed_label,
                        reviewer="system",
                        decision="AUTO_CORRECT",
                        reason=item.get("reason", "Post-correction recheck confirmed"),
                        round="AUTO",
                        dataset_version=version.version_number,
                        model_version=run.version,
                    )
                )
    db.commit()
    return {"modelId": model_id, "results": results}


@router.post("/predict/{model_id}")
async def predict_new_image(model_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    run = db.scalar(select(ModelRun).where(ModelRun.id == model_id))
    if not run or run.status != "completed" or not run.model_path:
        raise HTTPException(404, "Completed trained model not found")
    suffix = Path(file.filename or "upload.jpg").suffix.lower()
    if suffix not in SUPPORTED_IMAGE_SUFFIXES:
        raise HTTPException(400, "Please upload a JPG, JPEG, PNG, or WEBP image.")
    temp_dir = Path(get_settings().upload_dir).resolve() / "prediction_tests"
    temp_dir.mkdir(parents=True, exist_ok=True)
    target = temp_dir / f"{uuid4().hex}{suffix}"
    target.write_bytes(await file.read())
    try:
        result = predict_image(run.model_path, target)
        return {"modelId": run.id, "modelVersion": run.version, **result}
    except Exception as exc:
        raise HTTPException(500, f"Prediction failed: {type(exc).__name__}: {exc}") from exc
    finally:
        target.unlink(missing_ok=True)
