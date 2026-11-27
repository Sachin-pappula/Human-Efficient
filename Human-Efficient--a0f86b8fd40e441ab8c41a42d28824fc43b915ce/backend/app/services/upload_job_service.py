from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import UploadJob
from app.services.upload_service import (
    _dataset_type_for_bundle,
    _normalise_noise,
    inspect_dataset_files,
    register_uploaded_dataset,
)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _compact_result(result: dict[str, Any]) -> dict[str, Any]:
    """Keep persistent job results bounded even for archives with huge file counts."""
    result = dict(result)
    inspection = dict(result.get("inspection") or {})
    reports = inspection.get("fileReports") or []
    if len(reports) > 500:
        inspection["fileReports"] = reports[:500]
        inspection["fileReportsTruncated"] = True
        inspection["fileReportsTotal"] = len(reports)
    result["inspection"] = inspection
    return result


def _build_response(
    dataset,
    version,
    stored_files: list[dict[str, str]],
    inspected: dict[str, Any],
    final_samples: int,
    final_classes: int,
    final_noise: float,
    sample_limit: int,
    selected_names: list[str],
    normalized_noise: float | None,
) -> dict[str, Any]:
    return {
        "datasetId": dataset.id,
        "name": dataset.name,
        "fileName": selected_names[0] if len(selected_names) == 1 else None,
        "storedFile": stored_files[0]["storedName"] if len(stored_files) == 1 else None,
        "files": stored_files,
        "status": "validated",
        "version": version.version_number,
        "samples": final_samples,
        "classes": final_classes,
        "noiseRate": round(final_noise * 100.0, 2) if inspected.get("noise_rate") is not None or normalized_noise is not None else None,
        "noiseRateAvailable": inspected.get("noise_rate") is not None or normalized_noise is not None,
        "classSamplesPersisted": sample_limit,
        "classDistribution": inspected.get("class_distribution") or {},
        "noiseSource": inspected.get("noise_source", "configured" if normalized_noise is not None else "not_available"),
        "processing": {
            "validation": "complete",
            "candidateScoring": "pending" if inspected.get("ready_for_training") else "not_ready",
            "reviewRound": "not_started",
        },
        "validation": {
            "schema": "passed",
            "labels": "profiled" if inspected.get("labels") else "not_detected",
            "noise": "inferred" if inspected.get("noise_rate") is not None else ("configured" if normalized_noise is not None else "not_available"),
            "version": "created",
        },
        "inspection": {
            "purpose": inspected.get("purpose"),
            "structure": inspected.get("structure"),
            "filesInspected": inspected.get("files_inspected", len(selected_names)),
            "imagesFound": inspected.get("images_found", 0),
            "labelManifestsFound": inspected.get("label_manifests_found", 0),
            "archivesFound": inspected.get("archives_found", 0),
            "unlabeledImages": inspected.get("unlabeled_images", 0),
            "splitCounts": inspected.get("split_counts", {}),
            "readyForTraining": bool(inspected.get("ready_for_training")),
            "warnings": inspected.get("warnings", []),
            "fileReports": inspected.get("file_reports", []),
        },
        "message": (
            "Upload inspected, validated, and registered. Ready for supervised image training."
            if inspected.get("ready_for_training")
            else "Upload inspected and registered for inspection/inference or further label preparation."
        ),
    }


def process_upload_job(job_id: str) -> None:
    """Process one persisted upload job outside the request/response cycle."""
    db = SessionLocal()
    try:
        job = db.get(UploadJob, job_id)
        if not job:
            return
        job.status = "running"
        job.progress = 5
        job.started_at = _now()
        job.message = "Starting dataset inspection."
        db.commit()

        manifest_path = Path(job.manifest_path).resolve()
        if not manifest_path.exists():
            raise FileNotFoundError(f"Upload job manifest not found: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        stored_entries: list[tuple[str, Path, Path]] = []
        for entry in manifest["files"]:
            stored_entries.append((
                entry["name"],
                Path(entry["path"]).resolve(),
                Path(entry["extractionRoot"]).resolve(),
            ))

        job.progress = 15
        job.message = "Scanning archive structure and label metadata."
        db.commit()
        inspected = inspect_dataset_files(stored_entries)

        job.progress = 55
        job.message = "Inspection complete. Registering dataset records."
        db.commit()

        normalized_noise = _normalise_noise(manifest.get("noiseRate"))
        selected_names = [entry["name"] for entry in manifest["files"]]
        inferred_type = _dataset_type_for_bundle(inspected, manifest.get("datasetType"), selected_names)
        dataset, version, final_samples, final_classes, final_noise, sample_limit = register_uploaded_dataset(
            db,
            name=manifest["name"],
            description=manifest.get("description", ""),
            dataset_type=inferred_type,
            file_path=Path(manifest["uploadDir"]).resolve(),
            original_filename=selected_names[0] if selected_names else "upload.bin",
            inspected=inspected,
            samples_override=manifest.get("samples"),
            classes_override=manifest.get("classes"),
            noise_rate_override=normalized_noise,
        )
        job.dataset_id = dataset.id
        result = _build_response(
            dataset,
            version,
            manifest["storedFiles"],
            inspected,
            final_samples,
            final_classes,
            final_noise,
            sample_limit,
            selected_names,
            normalized_noise,
        )
        job.progress = 95
        job.message = "Finalizing dataset registration."
        job.result_json = json.dumps(_compact_result(result), separators=(",", ":"), default=str)
        db.commit()

        job.status = "completed"
        job.progress = 100
        job.completed_at = _now()
        job.message = result["message"]
        db.commit()
    except Exception as exc:
        db.rollback()
        failed = db.get(UploadJob, job_id)
        if failed:
            failed.status = "failed"
            failed.progress = min(int(failed.progress or 0), 99)
            failed.error_message = f"{type(exc).__name__}: {exc}"
            failed.message = "Dataset inspection failed. The uploaded files were retained for diagnosis/retry."
            failed.completed_at = _now()
            db.commit()
    finally:
        db.close()
