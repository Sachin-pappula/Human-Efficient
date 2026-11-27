from __future__ import annotations

import json
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models import UploadJob
from app.services.upload_job_service import process_upload_job
from app.services.upload_service import (
    inspect_dataset_bundle,
    register_uploaded_dataset,
    _dataset_type_for_bundle,
    _normalise_noise,
)

router = APIRouter(prefix="/uploads", tags=["uploads"])

ALLOWED_EXTENSIONS = {".csv", ".json", ".npz", ".zip", ".xlsx", ".xls", ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".jfif"}
MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB per file
MAX_BUNDLE_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB combined upload
ASYNC_UPLOAD_BYTES = 25 * 1024 * 1024  # Large bundles are processed outside the HTTP request.
STREAM_CHUNK_BYTES = 8 * 1024 * 1024


def _stored_file_dict(original_name: str, stored_name: str, size: int) -> dict[str, str]:
    return {"name": original_name, "storedName": stored_name, "size": str(size)}


def _build_response(
    dataset,
    version,
    stored_files: list[dict[str, str]],
    inspected: dict,
    final_samples: int,
    final_classes: int,
    final_noise: float,
    sample_limit: int,
    selected_names: list[str],
    normalized_noise: float | None,
) -> dict:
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


async def _save_upload_file(item: UploadFile, target: Path, limit: int, running_total: int) -> tuple[int, int]:
    target.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with target.open("wb") as output:
        while True:
            chunk = await item.read(STREAM_CHUNK_BYTES)
            if not chunk:
                break
            written += len(chunk)
            if written > limit:
                raise HTTPException(status_code=413, detail=f"File '{item.filename}' exceeds the 2 GB per-file limit.")
            if running_total + written > MAX_BUNDLE_BYTES:
                raise HTTPException(status_code=413, detail="The combined upload exceeds the 2 GB bundle limit.")
            output.write(chunk)
    if written == 0:
        raise HTTPException(status_code=400, detail=f"The uploaded file '{item.filename}' is empty.")
    return written, running_total + written


def _async_result_status(job: UploadJob) -> dict:
    result = None
    if job.result_json:
        try:
            result = json.loads(job.result_json)
        except Exception:
            result = None
    return {
        "jobId": job.id,
        "status": job.status,
        "progress": int(job.progress or 0),
        "datasetId": job.dataset_id,
        "message": job.message,
        "error": job.error_message or None,
        "result": result,
    }


@router.get("/jobs/{job_id}")
def get_upload_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(UploadJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Upload job not found.")
    return _async_result_status(job)


@router.post("/dataset")
async def upload_dataset(
    background_tasks: BackgroundTasks,
    file: UploadFile | None = File(None),
    files: list[UploadFile] | None = File(None),
    name: str | None = Form(None),
    description: str = Form(""),
    dataset_type: str | None = Form(None),
    samples: int | None = Form(None),
    classes: int | None = Form(None),
    noise_rate: float | None = Form(None),
    db: Session = Depends(get_db),
):
    upload_files: list[UploadFile] = []
    if files:
        upload_files.extend(files)
    if file is not None:
        upload_files.append(file)
    if not upload_files:
        raise HTTPException(status_code=400, detail="Please upload at least one file.")

    seen_names: set[str] = set()
    selected: list[UploadFile] = []
    for item in upload_files:
        original_name = Path(item.filename or "upload.bin").name
        if original_name in seen_names:
            continue
        seen_names.add(original_name)
        extension = Path(original_name).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '{extension}' for '{original_name}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
            )
        selected.append(item)

    settings = get_settings()
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    upload_id = uuid4().hex[:12]
    bundle_root = upload_dir / f"{upload_id}_bundle"
    bundle_root.mkdir(parents=True, exist_ok=True)

    stored_files: list[dict[str, str]] = []
    file_sources: list[tuple[str, Path, Path]] = []
    total_bytes = 0
    try:
        for index, item in enumerate(selected):
            original_name = Path(item.filename or f"upload_{index + 1}").name
            stored_name = f"{upload_id}_{index + 1}_{original_name}"
            target = upload_dir / stored_name
            size, total_bytes = await _save_upload_file(item, target, MAX_UPLOAD_BYTES, total_bytes)
            stored_files.append(_stored_file_dict(original_name, stored_name, size))
            extraction_root = bundle_root / f"file_{index + 1}"
            extraction_root.mkdir(parents=True, exist_ok=True)
            file_sources.append((original_name, target.resolve(), extraction_root.resolve()))
    except Exception:
        shutil.rmtree(bundle_root, ignore_errors=True)
        for entry in stored_files:
            (upload_dir / entry["storedName"]).unlink(missing_ok=True)
        raise

    normalized_noise = _normalise_noise(noise_rate)
    selected_names = [item[0] for item in file_sources]
    is_large = total_bytes >= ASYNC_UPLOAD_BYTES

    if is_large:
        job_id = f"upload-{uuid4().hex[:24]}"
        manifest_path = upload_dir / f"{job_id}_job.json"
        manifest = {
            "files": [
                {"name": name, "path": str(path), "extractionRoot": str(extraction_root)}
                for name, path, extraction_root in file_sources
            ],
            "storedFiles": stored_files,
            "uploadDir": str(upload_dir.resolve()),
            "name": name if name else (selected_names[0] if len(selected_names) == 1 else f"Upload bundle {upload_id}"),
            "description": description,
            "datasetType": dataset_type,
            "samples": samples,
            "classes": classes,
            "noiseRate": normalized_noise,
        }
        manifest_path.write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
        job = UploadJob(
            id=job_id,
            status="queued",
            progress=0,
            total_files=len(selected),
            total_bytes=total_bytes,
            manifest_path=str(manifest_path.resolve()),
            message="Upload saved. Waiting for background inspection.",
        )
        db.add(job)
        db.commit()
        background_tasks.add_task(process_upload_job, job_id)
        return {
            "status": "processing",
            "jobId": job_id,
            "progress": 0,
            "files": stored_files,
            "message": "Large dataset upload saved successfully. Inspection is running in the background.",
        }

    # Small uploads preserve the original synchronous response contract.
    bundle_entries = [(name, path.read_bytes(), extraction_root) for name, path, extraction_root in file_sources]
    try:
        inspected = inspect_dataset_bundle(bundle_entries)
        inferred_type = _dataset_type_for_bundle(inspected, dataset_type, selected_names)
        dataset, version, final_samples, final_classes, final_noise, sample_limit = register_uploaded_dataset(
            db,
            name=name or (selected_names[0] if len(selected_names) == 1 else f"Upload bundle {upload_id}"),
            description=description,
            dataset_type=inferred_type,
            file_path=upload_dir,
            original_filename=selected_names[0] if selected_names else "upload.bin",
            inspected=inspected,
            samples_override=samples,
            classes_override=classes,
            noise_rate_override=normalized_noise,
        )
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Unable to inspect/register the upload: {exc}") from exc

    return _build_response(
        dataset,
        version,
        stored_files,
        inspected,
        final_samples,
        final_classes,
        final_noise,
        sample_limit,
        selected_names,
        normalized_noise,
    )
