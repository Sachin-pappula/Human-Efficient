from __future__ import annotations

import csv
import io
import zipfile

from PIL import Image

from app.services.upload_service import inspect_dataset_bundle


def _image_bytes(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (12, 12), color).save(buf, format="PNG")
    return buf.getvalue()


def _xlsx_bytes(rows: list[dict[str, str]]) -> bytes:
    import openpyxl

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(list(rows[0].keys()))
    for row in rows:
        sheet.append(list(row.values()))
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


def test_zip_inspects_every_member_and_combines_excel_labels(tmp_path):
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("cat/cat01.png", _image_bytes((255, 0, 0)))
        archive.writestr("dog/dog01.png", _image_bytes((0, 255, 0)))
        archive.writestr(
            "labels.xlsx",
            _xlsx_bytes([
                {"image_file": "cat/cat01.png", "current_label": "cat"},
                {"image_file": "dog/dog01.png", "current_label": "dog"},
            ]),
        )

    extraction = tmp_path / "extract"
    extraction.mkdir()
    report = inspect_dataset_bundle([("dataset.zip", archive_buffer.getvalue(), extraction)])

    assert report["files_inspected"] == 1
    assert report["images_found"] == 2
    assert report["label_manifests_found"] == 1
    assert report["ready_for_training"] is True
    assert report["classes"] == 2
    assert report["class_distribution"] == {"cat": 1, "dog": 1}
    assert report["purpose"] == "training_dataset"
    assert any(item.get("file") == "labels.xlsx" for item in report["file_reports"])
    assert any(item.get("file") == "cat/cat01.png" for item in report["file_reports"])
    assert any(item.get("file") == "dog/dog01.png" for item in report["file_reports"])


def test_multiple_direct_files_are_combined(tmp_path):
    cat_path = tmp_path / "cat.png"
    dog_path = tmp_path / "dog.png"
    cat_path.write_bytes(_image_bytes((255, 0, 0)))
    dog_path.write_bytes(_image_bytes((0, 255, 0)))

    labels_csv = io.StringIO()
    writer = csv.DictWriter(labels_csv, fieldnames=["image_file", "current_label"])
    writer.writeheader()
    writer.writerow({"image_file": "cat.png", "current_label": "cat"})
    writer.writerow({"image_file": "dog.png", "current_label": "dog"})

    bundle_root = tmp_path / "bundle"
    bundle_root.mkdir()
    report = inspect_dataset_bundle([
        ("cat.png", cat_path.read_bytes(), bundle_root / "one"),
        ("dog.png", dog_path.read_bytes(), bundle_root / "two"),
        ("labels.csv", labels_csv.getvalue().encode("utf-8"), bundle_root / "three"),
    ])

    assert report["files_inspected"] == 3
    assert report["images_found"] == 2
    assert report["label_manifests_found"] == 1
    assert report["ready_for_training"] is True
    assert report["class_distribution"] == {"cat": 1, "dog": 1}


def test_single_image_is_accepted_for_inspection_but_not_training(tmp_path):
    image_root = tmp_path / "image"
    image_root.mkdir()
    report = inspect_dataset_bundle([("unseen.jpg", _image_bytes((20, 30, 40)), image_root)])

    assert report["files_inspected"] == 1
    assert report["images_found"] == 1
    assert report["ready_for_training"] is False
    assert report["purpose"] == "inspection_or_inference"
    assert report["classes"] == 0
    assert report["unlabeled_images"] == 1


def test_excel_label_manifest_is_profiled(tmp_path):
    report = inspect_dataset_bundle([
        (
            "labels.xlsx",
            _xlsx_bytes([
                {"image_file": "a.jpg", "current_label": "cat"},
                {"image_file": "b.jpg", "current_label": "dog"},
            ]),
            tmp_path / "excel",
        )
    ])

    assert report["files_inspected"] == 1
    assert report["images_found"] == 0
    assert report["label_manifests_found"] == 1
    assert report["purpose"] == "metadata_only"
    assert report["classes"] == 2


def test_explicit_test_split_is_inspected_but_not_training_data(tmp_path):
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("train/cat/c1.png", _image_bytes((255, 0, 0)))
        archive.writestr("train/dog/d1.png", _image_bytes((0, 255, 0)))
        archive.writestr("test/cat/c2.png", _image_bytes((240, 10, 10)))
        archive.writestr("test/dog/d2.png", _image_bytes((10, 240, 10)))
        archive.writestr(
            "labels.csv",
            "image_file,current_label\n"
            "train/cat/c1.png,cat\n"
            "train/dog/d1.png,dog\n"
            "test/cat/c2.png,cat\n"
            "test/dog/d2.png,dog\n",
        )

    extraction = tmp_path / "split"
    extraction.mkdir()
    report = inspect_dataset_bundle([("split.zip", archive_buffer.getvalue(), extraction)])

    assert report["ready_for_training"] is True
    assert report["images_found"] == 4
    assert report["split_counts"] == {"test": 2, "train": 2}
    assert any("Only train/unspecified images" in warning for warning in report["warnings"])


def test_disk_backed_zip_inspection_avoids_loading_archive_bytes(tmp_path):
    from app.services.upload_service import inspect_dataset_files

    archive = tmp_path / "disk_dataset.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("train/cat/cat01.png", _image_bytes((255, 0, 0)))
        z.writestr("train/dog/dog01.png", _image_bytes((0, 255, 0)))

    extraction = tmp_path / "disk_extract"
    extraction.mkdir()
    report = inspect_dataset_files([("disk_dataset.zip", archive, extraction)])

    assert report["images_found"] == 2
    assert report["ready_for_training"] is True
    assert report["class_distribution"] == {"cat": 1, "dog": 1}
