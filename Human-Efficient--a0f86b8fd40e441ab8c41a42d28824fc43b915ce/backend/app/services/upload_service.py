from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np
import pandas as pd
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import DatasetSample, SampleEvidence
from app.services.dataset_service import create_dataset
from app.schemas.common import DatasetCreate

LABEL_KEYS = ("label", "labels", "target", "targets", "class", "classes", "y", "current_label", "original_label")
ID_KEYS = ("id", "sample_id", "sampleid", "image_id", "imageid", "filename", "file_name", "path")
IMAGE_REF_KEYS = ("image_file", "filename", "file_name", "path", "image", "file", "image_path")
NOISE_KEYS = ("is_noisy", "is_noised", "noisy", "noise")
ORACLE_KEYS = ("oracle_label", "clean_label", "true_label", "ground_truth")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".jfif"}
LABEL_MANIFEST_NAMES = {"labels.csv", "labels.xlsx", "labels.xls", "annotations.csv", "annotations.xlsx", "annotations.xls", "annotation.csv", "annotation.xlsx", "annotation.xls"}
SUPPORTED_METADATA_EXTENSIONS = {".csv", ".json", ".npz", ".xlsx", ".xls"}
SPLIT_NAMES = {
    "train": "train",
    "training": "train",
    "val": "validation",
    "valid": "validation",
    "validation": "validation",
    "test": "test",
    "testing": "test",
    "predict": "predict",
    "prediction": "predict",
    "inference": "predict",
}
IGNORED_CLASS_DIRS = {
    "images", "image", "data", "dataset", "datasets", "train", "training", "val", "valid", "validation",
    "test", "testing", "predict", "prediction", "inference", "classes", "class", "labels", "label", "annotations",
}
MAX_EXTRACTED_FILES = 50000
MAX_EXTRACTED_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB uncompressed ZIP safety limit


def _normalise_noise(value: float | None) -> float | None:
    if value is None:
        return None
    normalized = float(value)
    if normalized > 1:
        normalized /= 100.0
    return min(max(normalized, 0.0), 1.0)


def _dataset_type_for_bundle(inspected: dict, requested: str | None, filenames: list[str]) -> str:
    if requested:
        return requested
    if inspected.get("purpose") == "training_dataset":
        return "image"
    if inspected.get("purpose") == "inspection_or_inference" and inspected.get("images_found"):
        return "image_inference"
    if all(Path(name).suffix.lower() == ".npz" for name in filenames if name):
        return "array"
    if any(Path(name).suffix.lower() in {".csv", ".xlsx", ".xls", ".json"} for name in filenames):
        return "tabular"
    return "image" if inspected.get("images_found") else "tabular"


def _find_key(mapping: dict[str, Any], candidates: tuple[str, ...]) -> str | None:
    lower = {str(k).strip().lower(): k for k in mapping}
    for candidate in candidates:
        if candidate in lower:
            return str(lower[candidate])
    return None


def _safe_scalar(value: Any) -> str:
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="ignore")
    if value is None:
        return ""
    return str(value)


def _normalise_member_name(name: str) -> str:
    return str(PurePosixPath(name.replace("\\", "/")))


def _split_hint(name: str) -> str:
    for part in Path(name).parts[:-1]:
        hint = SPLIT_NAMES.get(str(part).strip().lower())
        if hint:
            return hint
    return "unspecified"


def _infer_class_from_image_path(name: str) -> str | None:
    parts = list(Path(name).parts)
    if len(parts) < 2:
        return None
    for part in reversed(parts[:-1]):
        if part.lower() not in IGNORED_CLASS_DIRS:
            return part
    return None


def _row_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"rows": 0, "classes": 0, "labels": [], "ids": [], "image_refs": [], "class_distribution": {}, "noise_rate": None, "label_key": None, "image_key": None}

    label_key = _find_key(rows[0], LABEL_KEYS)
    id_key = _find_key(rows[0], ID_KEYS)
    image_key = _find_key(rows[0], IMAGE_REF_KEYS)
    noise_key = _find_key(rows[0], NOISE_KEYS)
    oracle_key = _find_key(rows[0], ORACLE_KEYS)

    labels: list[str] = []
    ids: list[str] = []
    image_refs: list[str] = []
    class_distribution: dict[str, int] = {}
    noisy_values: list[bool] = []

    for idx, row in enumerate(rows):
        label = _safe_scalar(row.get(label_key)) if label_key else ""
        label = label.strip()
        labels.append(label)
        if label:
            class_distribution[label] = class_distribution.get(label, 0) + 1
        ids.append((_safe_scalar(row.get(id_key)).strip() if id_key else "") or str(idx + 1))
        image_refs.append(_safe_scalar(row.get(image_key)).strip() if image_key else "")

        if noise_key is not None:
            value = row.get(noise_key)
            if isinstance(value, str):
                value = value.strip().lower()
            noisy_values.append(value in (True, 1, "1", "true", "yes", "y"))
        elif oracle_key is not None and label_key is not None:
            noisy_values.append(_safe_scalar(row.get(oracle_key)).strip() != label)

    noise_rate = float(sum(noisy_values)) / len(noisy_values) if noisy_values else None
    return {
        "rows": len(rows),
        "classes": len(class_distribution),
        "labels": labels,
        "ids": ids,
        "image_refs": image_refs,
        "class_distribution": class_distribution,
        "noise_rate": noise_rate,
        "label_key": label_key,
        "image_key": image_key,
        "noise_key": noise_key,
        "oracle_key": oracle_key,
    }


def _parse_csv(content: bytes) -> dict[str, Any]:
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    return _row_summary(rows)


def _parse_excel(content: bytes, filename: str) -> dict[str, Any]:
    try:
        sheets = pd.read_excel(io.BytesIO(content), sheet_name=None, engine=None)
    except ImportError as exc:
        raise ValueError("Excel support requires openpyxl for .xlsx or xlrd for .xls. Install backend requirements first.") from exc
    except Exception as exc:
        raise ValueError(f"Unable to read Excel file: {exc}") from exc

    chosen_rows: list[dict[str, Any]] = []
    sheet_reports: list[dict[str, Any]] = []
    for sheet_name, frame in sheets.items():
        if frame is None or frame.empty:
            sheet_reports.append({"sheet": str(sheet_name), "rows": 0, "usable": False})
            continue
        frame = frame.dropna(how="all")
        frame.columns = [str(c).strip() for c in frame.columns]
        rows = frame.where(pd.notna(frame), None).to_dict(orient="records")
        summary = _row_summary(rows)
        usable = bool(summary["label_key"] or summary["image_key"] or summary["rows"])
        if summary["label_key"] or summary["image_key"]:
            chosen_rows.extend(rows)
        sheet_reports.append({"sheet": str(sheet_name), "rows": len(rows), "usable": usable})

    if not chosen_rows:
        for sheet_name, frame in sheets.items():
            if frame is None or frame.empty:
                continue
            frame = frame.dropna(how="all")
            frame.columns = [str(c).strip() for c in frame.columns]
            chosen_rows.extend(frame.where(pd.notna(frame), None).to_dict(orient="records"))
            break

    summary = _row_summary(chosen_rows)
    summary["sheet_reports"] = sheet_reports
    summary["filename"] = Path(filename).name
    return summary


def _parse_json(content: bytes) -> dict[str, Any]:
    payload = json.loads(content.decode("utf-8"))
    if isinstance(payload, list):
        rows = [item for item in payload if isinstance(item, dict)]
        return _row_summary(rows)
    if isinstance(payload, dict):
        for key in ("samples", "records", "data", "items"):
            value = payload.get(key)
            if isinstance(value, list):
                rows = [item for item in value if isinstance(item, dict)]
                return _row_summary(rows)
    raise ValueError("JSON must contain a list of records or an object with samples/records/data/items.")


def _parse_npz(content: bytes) -> dict[str, Any]:
    with np.load(io.BytesIO(content), allow_pickle=True) as data:
        keys = set(data.files)
        sample_count = 0
        for key in ("sample_id", "sample_ids", "ids", "oracle_labels", "noisy_labels"):
            if key in keys:
                sample_count = int(len(data[key]))
                break
        if sample_count == 0 and data.files:
            first = data[data.files[0]]
            if getattr(first, "ndim", 0) > 0:
                sample_count = int(len(first))

        labels = None
        for key in ("noisy_labels", "labels", "current_noisy_label", "oracle_labels"):
            if key in keys:
                labels = data[key]
                break
        class_count = int(np.unique(labels).size) if labels is not None and len(labels) else 0
        noise_rate = None
        if "is_noisy" in keys:
            noise_rate = float(np.asarray(data["is_noisy"]).astype(bool).mean())
        elif "oracle_labels" in keys and "noisy_labels" in keys:
            oracle = np.asarray(data["oracle_labels"])
            noisy = np.asarray(data["noisy_labels"])
            if len(oracle) == len(noisy) and len(oracle):
                noise_rate = float(np.mean(oracle != noisy))
        label_list = [_safe_scalar(x) for x in labels] if labels is not None else []
        class_distribution: dict[str, int] = {}
        for label in label_list:
            class_distribution[label] = class_distribution.get(label, 0) + 1
        ids = [_safe_scalar(x) for x in data["sample_id"]] if "sample_id" in keys else [str(i + 1) for i in range(sample_count)]
        return {
            "rows": sample_count,
            "samples": sample_count,
            "classes": class_count,
            "noise_rate": noise_rate,
            "labels": label_list,
            "ids": ids,
            "image_refs": [],
            "class_distribution": class_distribution,
            "label_key": "labels" if label_list else None,
            "image_key": None,
        }


def _safe_extract(archive: zipfile.ZipFile, target: Path) -> list[str]:
    members = [m for m in archive.infolist() if not m.is_dir()]
    if len(members) > MAX_EXTRACTED_FILES:
        raise ValueError(f"ZIP contains too many files ({len(members)}). Limit is {MAX_EXTRACTED_FILES}.")
    total_size = 0
    normalised: list[str] = []
    target_resolved = target.resolve()
    for member in members:
        name = _normalise_member_name(member.filename)
        if not name or name.startswith("/") or ".." in PurePosixPath(name).parts:
            raise ValueError(f"Unsafe ZIP path: {member.filename}")
        total_size += int(member.file_size)
        if total_size > MAX_EXTRACTED_BYTES:
            raise ValueError("ZIP uncompressed size exceeds the 2 GB safety limit.")
        out = (target / name).resolve()
        if out != target_resolved and target_resolved not in out.parents:
            raise ValueError(f"Unsafe ZIP extraction path: {member.filename}")
        normalised.append(name)
    archive.extractall(target)
    return normalised


def _classify_file(name: str) -> tuple[str, str]:
    suffix = Path(name).suffix.lower()
    lower_name = Path(name).name.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "image", "image"
    if suffix in {".xlsx", ".xls", ".csv"}:
        if lower_name in LABEL_MANIFEST_NAMES or any(token in lower_name for token in ("label", "annotation")):
            return "label_manifest", "label_manifest"
        return "tabular", "metadata_or_labels"
    if suffix == ".json":
        return "metadata", "metadata_or_labels"
    if suffix == ".npz":
        return "array", "evidence_or_array"
    if suffix == ".zip":
        return "archive", "nested_archive"
    return "unsupported", "unsupported"


def _parse_manifest_rows(content: bytes, filename: str) -> dict[str, Any]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        return _parse_csv(content)
    if suffix in {".xlsx", ".xls"}:
        return _parse_excel(content, filename)
    if suffix == ".json":
        return _parse_json(content)
    return {"rows": 0, "classes": 0, "labels": [], "ids": [], "image_refs": [], "class_distribution": {}, "noise_rate": None}


def _resolve_manifest_records(
    image_entries: dict[str, dict[str, Any]],
    manifest_summaries: list[dict[str, Any]],
) -> tuple[list[dict[str, str]], list[str], float | None, list[str]]:
    records: list[dict[str, str]] = []
    used_images: set[str] = set()
    warnings: list[str] = []
    noise_values: list[float] = []

    basename_lookup: dict[str, str] = {}
    for key in image_entries:
        basename_lookup.setdefault(Path(key).name.lower(), key)

    for manifest in manifest_summaries:
        labels = manifest.get("labels", [])
        ids = manifest.get("ids", [])
        refs = manifest.get("image_refs", [])
        if not refs or not labels:
            continue
        for idx, label in enumerate(labels):
            if not label:
                continue
            ref = refs[idx] if idx < len(refs) else ""
            norm = _normalise_member_name(ref) if ref else ""
            match = image_entries.get(norm)
            if match is None and ref:
                match = image_entries.get(Path(norm).name)
            if match is None and ref:
                key = basename_lookup.get(Path(ref).name.lower())
                match = image_entries.get(key) if key else None
                if key:
                    norm = key
            if match is None:
                warnings.append(f"Label manifest '{manifest['name']}' references missing image '{ref}'.")
                continue
            if norm in used_images:
                continue
            used_images.add(norm)
            sample_id = (ids[idx] if idx < len(ids) else "") or Path(norm).stem or f"S{len(records) + 1:06d}"
            records.append({"id": sample_id, "label": str(label).strip(), "image_path": match["image_path"], "split": match.get("split", "unspecified")})
        if manifest.get("noise_rate") is not None:
            noise_values.append(float(manifest["noise_rate"]))

    noise_rate = float(sum(noise_values) / len(noise_values)) if noise_values else None
    return records, sorted(used_images), noise_rate, warnings


def _inspect_extracted_tree(extraction_root: Path, member_names: list[str], source_name: str) -> dict[str, Any]:
    image_entries: dict[str, dict[str, Any]] = {}
    manifest_summaries: list[dict[str, Any]] = []
    file_reports: list[dict[str, Any]] = []
    for name in member_names:
        kind, role = _classify_file(name)
        report = {"file": name, "kind": kind, "role": role, "split": _split_hint(name)}
        if kind == "image":
            key = _normalise_member_name(name)
            image_entries[key] = {"image_path": str((extraction_root / name).resolve()), "split": _split_hint(name), "infer_class": True, "label": ""}
            file_reports.append(report)
        elif kind == "label_manifest":
            try:
                summary = _parse_manifest_rows((extraction_root / name).read_bytes(), name)
                summary["name"] = name
                summary["source"] = source_name
                manifest_summaries.append(summary)
                report["rows"] = int(summary.get("rows") or 0)
                report["classes"] = int(summary.get("classes") or 0)
            except Exception as exc:
                report["error"] = str(exc)
            file_reports.append(report)
        else:
            file_reports.append(report)

    # Generic class-folder inference is used only if there is no usable manifest.
    records: list[dict[str, str]] = []
    has_image_label_manifest = any(m.get("label_key") and m.get("image_key") and any(m.get("image_refs") or []) for m in manifest_summaries)
    if not has_image_label_manifest:
        for idx, (name, info) in enumerate(sorted(image_entries.items()), start=1):
            if not info.get("infer_class"):
                continue
            label = _infer_class_from_image_path(name)
            if label:
                records.append({"id": Path(name).stem or f"S{idx:06d}", "label": label, "image_path": info["image_path"], "split": info.get("split", "unspecified")})

    manifest_records, used_images, manifest_noise, manifest_warnings = _resolve_manifest_records(image_entries, manifest_summaries)
    if has_image_label_manifest:
        records = manifest_records

    labels = [r["label"] for r in records if r.get("label")]
    class_distribution: dict[str, int] = {}
    for label in labels:
        class_distribution[label] = class_distribution.get(label, 0) + 1

    images_total = len(image_entries)
    labelled_images = len(records)
    unlabeled_images = max(0, images_total - len(used_images if manifest_records else records)) if manifest_records else max(0, images_total - labelled_images)
    split_counts: dict[str, int] = {}
    for name, info in image_entries.items():
        split = info.get("split", "unspecified")
        split_counts[split] = split_counts.get(split, 0) + 1

    warnings = list(manifest_warnings)
    if manifest_records and unlabeled_images:
        warnings.append(f"{unlabeled_images} image(s) were not matched to a label manifest row.")
    if images_total and not records:
        warnings.append("Images were found, but no reliable class labels could be inferred. This upload is suitable for inspection/inference, not supervised training.")
    if len(manifest_summaries) > 1:
        warnings.append("Multiple label/annotation manifests were found. The platform inspected all of them and used the first matching record per image.")

    training_records = [r for r in records if str(r.get("split") or "unspecified").lower() not in {"validation", "test", "predict"}]
    training_classes = {r.get("label") for r in training_records if r.get("label")}
    ready_for_training = bool(len(training_records) >= 2 and labelled_images == images_total and len(training_classes) >= 2)
    purpose = "training_dataset" if ready_for_training else "inspection_or_inference" if images_total else "metadata_only"
    if any(info.get("split") in {"test", "validation", "predict"} for info in image_entries.values()):
        warnings.append("Explicit evaluation/inference splits were detected. Only train/unspecified images are eligible for supervised training.")
    return {
        "samples": images_total if images_total else sum(int(m.get("rows") or 0) for m in manifest_summaries),
        "classes": len(class_distribution),
        "noise_rate": manifest_noise,
        "noise_source": "manifest" if manifest_noise is not None else "not_available",
        "labels": labels,
        "ids": [r["id"] for r in records],
        "class_distribution": class_distribution,
        "image_records": records,
        "image_entries": image_entries,
        "ready_for_training": ready_for_training,
        "purpose": purpose,
        "unlabeled_images": unlabeled_images,
        "split_counts": split_counts,
        "manifest_count": len(manifest_summaries),
        "file_reports": file_reports,
        "warnings": warnings,
        "source_files": sorted({report["file"] for report in file_reports}),
    }


def inspect_dataset_bundle(files: list[tuple[str, bytes | Path, Path | None]]) -> dict[str, Any]:
    """Inspect one or more uploaded files, including every member of ZIP archives.

    This function is intentionally dataset-agnostic. It never assumes Kaggle/Intel
    naming. It identifies images, label manifests, metadata, arrays, nested archives,
    and common split names from the actual content/path.
    """
    if not files:
        raise ValueError("At least one file is required.")

    temp_root: Path | None = None
    try:
        file_reports: list[dict[str, Any]] = []
        image_entries: dict[str, dict[str, Any]] = {}
        manifest_summaries: list[dict[str, Any]] = []
        metadata_reports: list[dict[str, Any]] = []
        nested_archives: list[dict[str, Any]] = []

        for filename, content, extraction_root in files:
            suffix = Path(filename).suffix.lower()
            if suffix == ".zip":
                if extraction_root is None:
                    raise ValueError("ZIP extraction directory is required.")
                archive_source = zipfile.ZipFile(content) if isinstance(content, Path) else zipfile.ZipFile(io.BytesIO(content))
                with archive_source as archive:
                    member_names = _safe_extract(archive, extraction_root)
                tree = _inspect_extracted_tree(extraction_root, member_names, filename)
                file_reports.append({
                    "file": filename,
                    "kind": "archive",
                    "role": "dataset_archive",
                    "files_inside": len(member_names),
                    "images": len([m for m in member_names if Path(m).suffix.lower() in IMAGE_EXTENSIONS]),
                    "label_manifests": tree["manifest_count"],
                    "split_counts": tree["split_counts"],
                    "warnings": tree["warnings"],
                })
                for report in tree["file_reports"]:
                    report = {**report, "archive": filename}
                    file_reports.append(report)
                for key, record in tree.get("image_entries", {}).items():
                    image_entries[str(Path(key).resolve())] = record
                # Re-create manifest summaries from files in the extraction tree to allow
                # them to match images from other uploaded files.
                for report in tree["file_reports"]:
                    if report.get("kind") == "label_manifest" and "error" not in report:
                        path = extraction_root / report["file"]
                        try:
                            summary = _parse_manifest_rows(path.read_bytes(), report["file"])
                            summary["name"] = f"{filename}:{report['file']}"
                            manifest_summaries.append(summary)
                        except Exception:
                            pass
                nested_archives.extend([r for r in tree["file_reports"] if r.get("kind") == "archive"])
            elif suffix in IMAGE_EXTENSIONS:
                if extraction_root is None:
                    raise ValueError("Internal storage path is required for direct image uploads.")
                if isinstance(content, Path):
                    target = content.resolve()
                else:
                    target = extraction_root / Path(filename).name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(content)
                key = str(target.resolve())
                image_entries[key] = {"id": target.stem, "label": "", "image_path": str(target.resolve()), "split": "unspecified", "infer_class": False}
                file_reports.append({"file": filename, "kind": "image", "role": "image", "images": 1, "split": "unspecified"})
            elif suffix in SUPPORTED_METADATA_EXTENSIONS:
                metadata_content = content.read_bytes() if isinstance(content, Path) else content
                summary = _parse_manifest_rows(metadata_content, filename)
                if suffix in {".csv", ".xlsx", ".xls", ".json"}:
                    summary["name"] = filename
                    manifest_summaries.append(summary)
                kind, role = _classify_file(filename)
                metadata_reports.append({"file": filename, "kind": kind, "role": role, "rows": int(summary.get("rows") or 0), "classes": int(summary.get("classes") or 0)})
                file_reports.append(metadata_reports[-1])
            else:
                file_reports.append({"file": filename, "kind": "unsupported", "role": "unsupported"})

        # Re-run manifest resolution against the complete image bundle (ZIP + direct files).
        # For direct images, normalize lookup by basename to allow labels.csv/xlsx to refer
        # to the uploaded filename only.
        direct_manifest_warnings: list[str] = []
        # Build image lookup under synthetic normalized paths and basenames.
        image_lookup: dict[str, dict[str, Any]] = {}
        base_lookup: dict[str, dict[str, Any]] = {}
        for key, value in image_entries.items():
            image_lookup[key] = value
            base_lookup.setdefault(Path(key).name.lower(), value)

        records: list[dict[str, str]] = []
        used: set[str] = set()
        noise_values: list[float] = []
        for manifest in manifest_summaries:
            labels = manifest.get("labels", [])
            ids = manifest.get("ids", [])
            refs = manifest.get("image_refs", [])
            if not refs or not labels:
                continue
            for idx, label in enumerate(labels):
                if not label:
                    continue
                ref = _normalise_member_name(refs[idx] if idx < len(refs) else "")
                match = image_lookup.get(ref)
                if match is None:
                    match = base_lookup.get(Path(ref).name.lower()) if ref else None
                if match is None:
                    # Try matching a suffix/path among extracted ZIP members.
                    matches = [v for k, v in image_lookup.items() if k.endswith("/" + ref)] if ref else []
                    match = matches[0] if matches else None
                if match is None:
                    direct_manifest_warnings.append(f"Label manifest '{manifest['name']}' references missing image '{ref}'.")
                    continue
                image_key = str(Path(match["image_path"]).resolve())
                if image_key in used:
                    continue
                used.add(image_key)
                sample_id = (ids[idx] if idx < len(ids) else "") or Path(match["image_path"]).stem or f"S{len(records)+1:06d}"
                records.append({"id": sample_id, "label": str(label).strip(), "image_path": match["image_path"], "split": match.get("split", "unspecified")})
            if manifest.get("noise_rate") is not None:
                noise_values.append(float(manifest["noise_rate"]))

        # Infer class folders only when no image-to-label manifest is present.
        has_image_label_manifest = any(m.get("label_key") and m.get("image_key") and any(m.get("image_refs") or []) for m in manifest_summaries)
        if not records and not has_image_label_manifest:
            for key, info in sorted(image_entries.items()):
                label = info.get("label") or (_infer_class_from_image_path(key) if info.get("infer_class") else None)
                if label:
                    records.append({"id": info.get("id") or Path(key).stem, "label": label, "image_path": info["image_path"], "split": info.get("split", "unspecified")})

        class_distribution: dict[str, int] = {}
        for record in records:
            label = record.get("label", "").strip()
            if label:
                class_distribution[label] = class_distribution.get(label, 0) + 1
        if not image_entries and not class_distribution:
            for manifest in manifest_summaries:
                for label, count in (manifest.get("class_distribution") or {}).items():
                    class_distribution[label] = class_distribution.get(label, 0) + int(count)
        images_total = len(image_entries)
        labelled_images = len({str(Path(r["image_path"]).resolve()) for r in records})
        unlabeled_images = max(0, images_total - labelled_images)
        split_counts: dict[str, int] = {}
        for info in image_entries.values():
            split = info.get("split", "unspecified")
            split_counts[split] = split_counts.get(split, 0) + 1

        warnings = list(direct_manifest_warnings)
        if len(manifest_summaries) > 1:
            warnings.append("Multiple metadata/label manifests were inspected. For image training, the first matching label row per image is used.")
        if images_total and unlabeled_images:
            warnings.append(f"{unlabeled_images} image(s) have no resolved label. The dataset can be inspected, but supervised training is not ready until all training images are labeled.")
        if not images_total and manifest_summaries:
            warnings.append("No images were found. The upload contains metadata/labels only and cannot train an image classifier by itself.")
        if nested_archives:
            warnings.append("Nested archive files were inspected as archive entries but not recursively unpacked. Upload the inner archive directly if its images are required for training.")

        training_records = [r for r in records if str(r.get("split") or "unspecified").lower() not in {"validation", "test", "predict"}]
        training_classes = {r.get("label") for r in training_records if r.get("label")}
        ready_for_training = bool(len(training_records) >= 2 and labelled_images == images_total and len(training_classes) >= 2)
        purpose = "training_dataset" if ready_for_training else "inspection_or_inference" if images_total else "metadata_only"
        if any(info.get("split") in {"test", "validation", "predict"} for info in image_entries.values()):
            warnings.append("Explicit evaluation/inference splits were detected. Only train/unspecified images are eligible for supervised training.")
        noise_rate = float(sum(noise_values) / len(noise_values)) if noise_values else None
        source_files = [str(item.get("file")) for item in file_reports if item.get("file")]
        return {
            "samples": images_total if images_total else sum(int(m.get("rows") or 0) for m in manifest_summaries),
            "classes": len(class_distribution),
            "noise_rate": noise_rate,
            "noise_source": "manifest" if noise_rate is not None else "not_available",
            "labels": [r["label"] for r in records],
            "ids": [r["id"] for r in records],
            "class_distribution": class_distribution,
            "image_records": records,
            "ready_for_training": ready_for_training,
            "purpose": purpose,
            "unlabeled_images": unlabeled_images,
            "split_counts": split_counts,
            "manifest_count": len(manifest_summaries),
            "file_reports": file_reports,
            "warnings": warnings,
            "source_files": source_files,
            "files_inspected": len(files),
            "images_found": images_total,
            "label_manifests_found": len(manifest_summaries),
            "archives_found": sum(1 for f in file_reports if f.get("kind") == "archive" and f.get("file") in source_files),
            "structure": "labeled_image_dataset" if ready_for_training else "image_bundle" if images_total else "metadata_bundle",
        }
    except zipfile.BadZipFile as exc:
        raise ValueError("One of the uploaded ZIP files is not a valid ZIP archive.") from exc


def inspect_dataset_files(files: list[tuple[str, Path, Path]]) -> dict[str, Any]:
    """Inspect stored upload files without loading large ZIP archives into RAM.

    ZIP archives are opened directly from disk; CSV/JSON/Excel metadata is read only
    when it must be parsed. Direct images are referenced in-place. This is the disk-backed
    path used by asynchronous large-upload processing.
    """
    if not files:
        raise ValueError("At least one file is required.")
    return inspect_dataset_bundle([(name, path, extraction_root) for name, path, extraction_root in files])


def _parse_image_zip(content: bytes, extraction_root: Path) -> dict[str, Any]:
    """Backward-compatible ZIP parser used by existing tests and integrations."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            member_names = _safe_extract(archive, extraction_root)
        result = _inspect_extracted_tree(extraction_root, member_names, "image.zip")
        if result.get("ready_for_training") and not result.get("manifest_count"):
            result["noise_source"] = "folder_inference"
        return result
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=400, detail=f"Unable to validate image ZIP: {exc}") from exc


def inspect_dataset(content: bytes, filename: str, extraction_root: Path | None = None) -> dict[str, Any]:
    """Backward-compatible single-file inspector."""
    if extraction_root is not None:
        files = [(filename, content, extraction_root)]
    else:
        files = [(filename, content, None)]
    try:
        return inspect_dataset_bundle(files)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Unable to validate {filename}: {exc}") from exc


def register_uploaded_dataset(
    db: Session,
    *,
    name: str,
    description: str,
    dataset_type: str,
    file_path: Path,
    original_filename: str,
    inspected: dict[str, Any],
    samples_override: int | None,
    classes_override: int | None,
    noise_rate_override: float | None,
):
    image_types = {"image", "image_inference"}
    if dataset_type in image_types and inspected.get("image_records"):
        samples = int(inspected.get("samples") or len(inspected.get("image_records") or []))
        classes = int(inspected.get("classes") or 0)
    else:
        samples = samples_override if samples_override and samples_override > 0 else int(inspected.get("samples") or 0)
        classes = classes_override if classes_override and classes_override > 0 else int(inspected.get("classes") or 0)

    inferred_noise = inspected.get("noise_rate")
    noise_rate = noise_rate_override if noise_rate_override is not None else inferred_noise
    if noise_rate is None:
        noise_rate = 0.0

    payload = DatasetCreate(
        name=name,
        description=description,
        dataset_type=dataset_type,
        samples=samples,
        classes=classes,
        noise_rate=float(noise_rate),
    )
    noise_source = str(inspected.get("noise_source") or ("configured" if noise_rate_override is not None else "not_available"))
    dataset = create_dataset(db, payload, noise_source=noise_source)
    version = dataset.versions[0]

    labels = inspected.get("labels") or []
    ids = inspected.get("ids") or []
    image_records = inspected.get("image_records") or []
    sample_limit = len(image_records) if image_records else min(len(labels), len(ids))

    if image_records:
        records = image_records[:sample_limit]
    else:
        records = [
            {"id": ids[i], "label": labels[i] if labels[i] else "unknown", "image_path": str(file_path), "split": "unspecified"}
            for i in range(sample_limit)
        ]

    if records:
        # Large image datasets (for example 20k+ images) can make one-by-one
        # ORM inserts extremely slow.  Use SQLAlchemy bulk mappings so the
        # upload/inspection request spends its time on actual dataset work
        # rather than issuing tens of thousands of individual INSERTs.
        sample_rows = []
        evidence_rows = []
        selection_reason = (
            "Awaiting model evidence"
            if dataset_type == "image"
            else "Inference/inspection image; not part of supervised training"
        )
        for idx, record in enumerate(records):
            sample_id = f"{dataset.id}-s{idx + 1:06d}"
            label = record.get("label") or "unknown"
            sample_rows.append({
                "id": sample_id,
                "dataset_version_id": version.id,
                "original_sample_id": str(record.get("id") or f"S{idx + 1:06d}"),
                "storage_path": str(record.get("image_path") or file_path),
                "original_label": label,
                "current_label": label,
                "dataset_split": str(record.get("split") or "unspecified"),
                "predicted_label": "unknown",
                "subgroup": label,
                "review_status": "not_required" if dataset_type == "image_inference" else "pending",
            })
            evidence_rows.append({
                "sample_id": sample_id,
                "priority": "unscored",
                "priority_rank": 0,
                "selection_reason": selection_reason,
            })

        db.bulk_insert_mappings(DatasetSample, sample_rows)
        db.bulk_insert_mappings(SampleEvidence, evidence_rows)

    db.commit()
    db.refresh(dataset)
    return dataset, version, samples, classes, float(noise_rate), sample_limit
