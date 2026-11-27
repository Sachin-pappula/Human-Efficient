import json
from pathlib import Path
from app.models import Dataset, DatasetSample, ModelMetric, ModelRun, Review, LabelProvenance


def _available_labels_from_sample(sample: DatasetSample) -> list[str]:
    """Return the label catalog for the sample's dataset version.

    The reviewer needs the complete class catalog, not just the current/model
    label. We intentionally include current, original and predicted labels so
    a noisy dataset can still expose a class that has temporarily disappeared
    from current labels.
    """
    labels: set[str] = set()
    version = sample.dataset_version
    if version and version.samples:
        for item in version.samples:
            for value in (item.current_label, item.original_label, item.predicted_label):
                if value and value not in {"unknown", "None"}:
                    labels.add(str(value).strip())
    for value in (sample.current_label, sample.original_label, sample.predicted_label):
        if value and value not in {"unknown", "None"}:
            labels.add(str(value).strip())
    return sorted(label for label in labels if label)


def review_sample_to_dict(sample: DatasetSample, available_labels: list[str] | None = None) -> dict:
    """Reviewer-safe representation that never exposes the stored current label."""
    e = sample.evidence
    suffix = Path(sample.storage_path).suffix.lower() if sample.storage_path else ""
    image_url = f"/api/samples/{sample.id}/image" if suffix in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".jfif"} else None
    labels = available_labels if available_labels is not None else _available_labels_from_sample(sample)
    return {
        "id": sample.id,
        "datasetId": sample.dataset_version.dataset_id if sample.dataset_version else None,
        "datasetVersionId": sample.dataset_version_id,
        "originalSampleId": sample.original_sample_id,
        "imageUrl": image_url,
        "predictedLabel": sample.predicted_label,
        "reviewStatus": sample.review_status,
        "datasetVersion": sample.dataset_version.version_number if sample.dataset_version else "v1",
        "availableLabels": labels,
        "classCount": len(labels),
        "confidence": e.confidence if e else 0.0,
        "loss": e.loss if e else 0.0,
        "uncertainty": e.uncertainty if e else 0.0,
        "suspicionScore": e.suspicion_score if e else 0.0,
        "influenceScore": e.influence_score if e else 0.0,
        "diversityScore": e.diversity_score if e else 0.0,
        "priority": e.priority if e else "unscored",
        "rank": e.priority_rank if e else 0,
        "selectionReason": e.selection_reason if e else "Awaiting model evidence",
        "predictionSource": e.prediction_source if e else "unscored",
        "oofFold": e.oof_fold if e else None,
        "topMargin": e.top_margin if e else 0.0,
        "neighborSupport": e.neighbor_support if e else 0.0,
        "decisionBand": e.decision_band if e else "unscored",
        "modelVersion": "ResNet-18 V1" if sample.dataset_version and sample.dataset_version.dataset_id == "ds-cifar10" and e and any((e.confidence, e.loss, e.uncertainty, e.suspicion_score, e.influence_score, e.diversity_score)) else ("Imported model evidence" if e and any((e.confidence, e.loss, e.uncertainty, e.suspicion_score, e.influence_score, e.diversity_score)) else "Not scored"),
    }


def sample_to_dict(sample: DatasetSample) -> dict:
    e = sample.evidence
    suffix = Path(sample.storage_path).suffix.lower() if sample.storage_path else ""
    image_url = f"/api/samples/{sample.id}/image" if suffix in {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".jfif"} else None
    available_labels = _available_labels_from_sample(sample)
    return {
        "id": sample.id,
        "datasetId": sample.dataset_version.dataset_id if sample.dataset_version else None,
        "datasetVersionId": sample.dataset_version_id,
        "originalSampleId": sample.original_sample_id,
        "storagePath": sample.storage_path,
        "imageUrl": image_url,
        "originalLabel": sample.original_label,
        "currentLabel": sample.current_label,
        "datasetSplit": sample.dataset_split or "unspecified",
        "predictedLabel": sample.predicted_label,
        "reviewStatus": sample.review_status,
        "datasetVersion": sample.dataset_version.version_number if sample.dataset_version else "v1",
        "confidence": e.confidence if e else 0.0,
        "loss": e.loss if e else 0.0,
        "uncertainty": e.uncertainty if e else 0.0,
        "suspicionScore": e.suspicion_score if e else 0.0,
        "influenceScore": e.influence_score if e else 0.0,
        "diversityScore": e.diversity_score if e else 0.0,
        "priority": e.priority if e else "unscored",
        "rank": e.priority_rank if e else 0,
        "selectionReason": e.selection_reason if e else "Awaiting model evidence",
        "predictionSource": e.prediction_source if e else "unscored",
        "oofFold": e.oof_fold if e else None,
        "topMargin": e.top_margin if e else 0.0,
        "neighborSupport": e.neighbor_support if e else 0.0,
        "decisionBand": e.decision_band if e else "unscored",
        "availableLabels": available_labels,
        "classCount": len(available_labels),
        "modelVersion": "ResNet-18 V1" if sample.dataset_version and sample.dataset_version.dataset_id == "ds-cifar10" and e and any((e.confidence, e.loss, e.uncertainty, e.suspicion_score, e.influence_score, e.diversity_score)) else ("Imported model evidence" if e and any((e.confidence, e.loss, e.uncertainty, e.suspicion_score, e.influence_score, e.diversity_score)) else "Not scored"),
    }


def review_to_dict(r: Review) -> dict:
    return {
        "id": r.id,
        "sampleId": r.sample_id,
        "reviewer": r.reviewer,
        "decision": r.decision,
        "oldLabel": r.old_label,
        "newLabel": r.new_label,
        "round": r.round,
        "timestamp": r.reviewed_at.isoformat(timespec="seconds"),
        "comment": r.comment,
    }


def provenance_to_dict(p: LabelProvenance) -> dict:
    return {
        "id": p.id,
        "sampleId": p.sample_id,
        "originalLabel": p.original_label,
        "oldLabel": p.old_label,
        "newLabel": p.new_label,
        "reviewer": p.reviewer,
        "decision": p.decision,
        "reason": p.reason,
        "round": p.round,
        "datasetVersion": p.dataset_version,
        "modelVersion": p.model_version,
        "timestamp": p.timestamp.isoformat(timespec="seconds"),
    }


def model_to_dict(model: ModelRun, metric: ModelMetric | None, version: str) -> dict:
    metric = metric or ModelMetric(id="tmp", model_run_id=model.id)
    return {
        "id": model.id,
        "name": model.version,
        "version": model.version,
        "notes": (
            "Actual trained/evaluated model."
            if model.status == "completed"
            else "Demo/placeholder record — no completed training/evaluation is stored for this model."
        ),
        "datasetVersion": version,
        "parentModel": model.parent_model_id,
        "status": model.status,
        "epochs": model.epochs,
        "batchSize": model.batch_size,
        "learningRate": model.learning_rate,
        "trainingTime": model.training_time,
        "started": model.started_at.isoformat(timespec="seconds") if model.started_at else None,
        "completed": model.completed_at.isoformat(timespec="seconds") if model.completed_at else None,
        "accuracy": metric.accuracy if model.status == "completed" else None,
        "macroF1": metric.macro_f1 if model.status == "completed" else None,
        "classGap": metric.class_gap if model.status == "completed" else None,
    }
