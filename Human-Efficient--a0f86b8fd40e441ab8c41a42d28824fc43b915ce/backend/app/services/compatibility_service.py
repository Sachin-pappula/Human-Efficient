from __future__ import annotations

import difflib
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClassMapping, DatasetClassCatalog, DatasetSample, DatasetVersion, ModelClassCatalog, ModelRun
from app.ml.image_classifier import image_net_familiarity

ALIASES = {
    "car": "automobile",
    "cars": "automobile",
    "automobile": "automobile",
    "bike": "bicycle",
    "bikes": "bicycle",
    "bicycle": "bicycle",
    "cell phone": "mobile phone",
    "cellphone": "mobile phone",
    "mobile": "mobile phone",
    "television": "tv",
    "tv": "tv",
}


def _norm(value: str) -> str:
    return " ".join(str(value).strip().lower().replace("_", " ").replace("-", " ").split())


def _canonical(value: str) -> str:
    normalized = _norm(value)
    return ALIASES.get(normalized, normalized)


def dataset_classes(db: Session, version: DatasetVersion) -> list[dict]:
    counts = Counter(
        sample.current_label.strip()
        for sample in db.scalars(select(DatasetSample).where(DatasetSample.dataset_version_id == version.id)).all()
        if sample.current_label and sample.current_label.strip()
    )
    rows = []
    for name, count in sorted(counts.items(), key=lambda item: item[0].lower()):
        rows.append({"name": name, "count": int(count)})
    return rows


def get_model_class_catalog(db: Session, model_id: str | None = None) -> tuple[ModelRun | None, list[str]]:
    query = select(ModelRun).where(ModelRun.status == "completed").order_by(ModelRun.completed_at.desc().nullslast(), ModelRun.started_at.desc().nullslast())
    if model_id:
        query = select(ModelRun).where(ModelRun.id == model_id, ModelRun.status == "completed")
    model = db.scalar(query)
    if not model:
        return None, []
    rows = db.scalars(select(ModelClassCatalog).where(ModelClassCatalog.model_run_id == model.id).order_by(ModelClassCatalog.class_id)).all()
    labels = [row.class_name for row in rows]
    return model, labels


def analyse_dataset_compatibility(db: Session, dataset_id: str, model_id: str | None = None) -> dict:
    version = db.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset_id == dataset_id)
        .order_by(DatasetVersion.created_at.desc())
    )
    if not version:
        raise ValueError("Dataset version not found")
    model, known_classes = get_model_class_catalog(db, model_id)
    if not known_classes and model and model.model_path:
        try:
            import json
            from pathlib import Path
            config_path = Path(model.model_path).with_name("classes.json")
            if config_path.exists():
                payload = json.loads(config_path.read_text(encoding="utf-8"))
                known_classes = [str(x) for x in payload.get("labels", [])]
                for index, class_name in enumerate(known_classes):
                    exists = db.scalar(select(ModelClassCatalog).where(ModelClassCatalog.model_run_id == model.id, ModelClassCatalog.class_id == index))
                    if not exists:
                        db.add(ModelClassCatalog(id=f"mcc-{uuid4().hex[:20]}", model_run_id=model.id, class_id=index, class_name=class_name, source="checkpoint"))
                db.commit()
        except Exception:
            known_classes = []

    classes = dataset_classes(db, version)
    known_norm = {_canonical(name): name for name in known_classes}
    mapping_rows = db.scalars(
        select(ClassMapping).where(ClassMapping.dataset_version_id == version.id)
    ).all()
    mapping_by_source = {row.source_class_name: row for row in mapping_rows}
    rows = []
    known = []
    new = []
    possible = []
    known_norm_lookup = {_norm(name): name for name in known_classes}
    for item in classes:
        source = item["name"]
        normalized = _norm(source)
        saved_mapping = mapping_by_source.get(source)
        if saved_mapping and saved_mapping.status == "confirmed" and saved_mapping.target_class_name:
            known.append({
                "name": source,
                "count": item["count"],
                "matchedTo": saved_mapping.target_class_name,
                "matchType": "confirmed_mapping",
                "status": "confirmed",
            })
            continue
        if saved_mapping and saved_mapping.status == "rejected":
            new.append({"name": source, "count": item["count"], "matchType": "new", "mappingRejected": True})
            continue
        if normalized in known_norm_lookup:
            target = known_norm_lookup[normalized]
            known.append({"name": source, "count": item["count"], "matchedTo": target, "matchType": "exact", "status": "confirmed"})
            continue

        canonical_source = _canonical(source)
        if canonical_source in known_norm and _norm(source) != _norm(known_norm[canonical_source]):
            target = known_norm[canonical_source]
            possible.append({"source": source, "target": target, "matchType": "semantic_candidate", "status": "pending_confirmation", "confidenceHint": "name alias; user confirmation required"})
            continue

        best = None
        best_ratio = 0.0
        for candidate in known_classes:
            ratio = difflib.SequenceMatcher(None, _norm(source), _norm(candidate)).ratio()
            if ratio > best_ratio:
                best_ratio, best = ratio, candidate
        if best and best_ratio >= 0.82:
            possible.append({"source": source, "target": best, "matchType": "name_similarity", "status": "pending_confirmation", "similarity": round(best_ratio, 3)})
        else:
            new.append({"name": source, "count": item["count"], "matchType": "new"})

    # Keep a persistent class catalog snapshot for this dataset version.
    existing = {row.class_name: row for row in db.scalars(select(DatasetClassCatalog).where(DatasetClassCatalog.dataset_version_id == version.id)).all()}
    for item in classes:
        row = existing.get(item["name"])
        if row is None:
            row = DatasetClassCatalog(
                id=f"dcc-{uuid4().hex[:20]}",
                dataset_version_id=version.id,
                class_name=item["name"],
                sample_count=item["count"],
            )
            db.add(row)
        else:
            row.sample_count = item["count"]
        match = next((entry for entry in known if entry["name"] == item["name"]), None)
        if match:
            row.match_class_name = match["matchedTo"]
            row.match_type = match["matchType"]
            row.mapping_status = match["status"]
        else:
            match = next((entry for entry in possible if entry["source"] == item["name"]), None)
            if match:
                row.match_class_name = match["target"]
                row.match_type = match["matchType"]
                row.mapping_status = "pending_confirmation"
            elif mapping_by_source.get(item["name"]) and mapping_by_source[item["name"]].status == "rejected":
                row.match_class_name = None
                row.match_type = "rejected"
                row.mapping_status = "rejected"
            else:
                row.match_class_name = None
                row.match_type = "new"
                row.mapping_status = "unresolved"
    db.commit()

    dataset_class_list = [
        {
            "name": item["name"],
            "count": item["count"],
            "status": "known" if any(x["name"] == item["name"] and x.get("matchType") == "exact" for x in known) else "mapped" if any(x["name"] == item["name"] and x.get("matchType") == "confirmed_mapping" for x in known) else "new" if any(x["name"] == item["name"] for x in new) else "possible_match",
            "pretrainedFamiliarity": image_net_familiarity(item["name"]),
        }
        for item in classes
    ]
    min_count = min((item["count"] for item in classes), default=0)
    max_count = max((item["count"] for item in classes), default=0)
    imbalance_ratio = (max_count / min_count) if min_count else None
    return {
        "datasetId": dataset_id,
        "datasetVersionId": version.id,
        "datasetVersion": version.version_number,
        "images": version.sample_count,
        "classes": dataset_class_list,
        "classCount": len(classes),
        "knownClasses": known,
        "newClasses": new,
        "possibleMappings": possible,
        "currentModel": {
            "id": model.id if model else None,
            "version": model.version if model else None,
            "classes": known_classes,
            "classCount": len(known_classes),
            "status": "available" if model else "no_completed_model",
        },
        "trainingReadiness": {
            "labelsDetected": bool(classes),
            "minimumClassCount": min_count,
            "maximumClassCount": max_count,
            "imbalanceRatio": round(imbalance_ratio, 3) if imbalance_ratio is not None else None,
            "warnings": [
                f"Class counts vary by about {imbalance_ratio:.1f}x." if imbalance_ratio and imbalance_ratio >= 5 else "",
                "At least one class has fewer than 3 images; held-out noise detection will be limited." if min_count and min_count < 3 else "",
                "No completed model exists yet; pretrained ResNet-18 visual knowledge will be used as the starting point." if not model else "",
            ],
        },
        "broadVisualKnowledge": {
            "backbone": "ImageNet-pretrained ResNet-18 when weights are available",
            "purpose": "General visual representation only; it is not treated as ground truth for uploaded labels.",
        },
        "requiresExpansion": bool(new),
        "requiresMappingConfirmation": bool(possible),
    }


def confirm_mapping(db: Session, dataset_version_id: str, source_class: str, target_class: str | None, action: str, reviewer: str) -> dict:
    if action not in {"confirm", "reject"}:
        raise ValueError("Action must be confirm or reject")
    version = db.get(DatasetVersion, dataset_version_id)
    if not version:
        raise ValueError("Dataset version not found")
    if action == "confirm":
        target_class = (target_class or "").strip()
        if not target_class:
            raise ValueError("A target class is required when confirming a mapping")
    row = db.scalar(select(ClassMapping).where(ClassMapping.dataset_version_id == dataset_version_id, ClassMapping.source_class_name == source_class))
    if row is None:
        row = ClassMapping(
            id=f"map-{uuid4().hex[:20]}",
            dataset_version_id=dataset_version_id,
            source_class_name=source_class,
        )
        db.add(row)
    row.target_class_name = target_class if action == "confirm" else None
    row.mapping_type = "confirmed" if action == "confirm" else "rejected"
    row.status = "confirmed" if action == "confirm" else "rejected"
    row.confirmed_by = reviewer
    catalog = db.scalar(select(DatasetClassCatalog).where(DatasetClassCatalog.dataset_version_id == dataset_version_id, DatasetClassCatalog.class_name == source_class))
    if catalog:
        catalog.match_class_name = target_class if action == "confirm" else None
        catalog.mapping_status = "confirmed" if action == "confirm" else "rejected"
        catalog.match_type = "confirmed_mapping" if action == "confirm" else "rejected"

    if action == "confirm":
        # Normalize the dataset taxonomy so the confirmed alias is not later
        # interpreted as a noisy-label disagreement. The original label remains
        # preserved for audit/provenance.
        from app.models import LabelProvenance
        samples = db.scalars(
            select(DatasetSample).where(
                DatasetSample.dataset_version_id == dataset_version_id,
                DatasetSample.current_label == source_class,
            )
        ).all()
        for sample in samples:
            old_label = sample.current_label
            if old_label == target_class:
                continue
            sample.current_label = target_class
            if sample.predicted_label == source_class:
                sample.predicted_label = target_class
            db.add(
                LabelProvenance(
                    id=f"prov-map-{uuid4().hex[:20]}",
                    sample_id=sample.id,
                    original_label=sample.original_label,
                    old_label=old_label,
                    new_label=target_class,
                    reviewer=reviewer or "system",
                    decision="CLASS_MAPPING",
                    reason=f"User confirmed dataset class mapping: {source_class} → {target_class}",
                    round="CLASS-MAP",
                    dataset_version=version.version_number,
                    model_version="Class taxonomy normalization",
                )
            )
        canonical_counts = {
            label: count
            for label, count in Counter(
                sample.current_label.strip()
                for sample in db.scalars(select(DatasetSample).where(DatasetSample.dataset_version_id == dataset_version_id)).all()
                if sample.current_label and sample.current_label.strip()
            ).items()
        }
        version.class_count = len(canonical_counts)

    db.commit()
    return {
        "datasetVersionId": dataset_version_id,
        "source": source_class,
        "target": target_class if action == "confirm" else None,
        "status": row.status,
        "normalizedSamples": len(samples) if action == "confirm" else 0,
    }
