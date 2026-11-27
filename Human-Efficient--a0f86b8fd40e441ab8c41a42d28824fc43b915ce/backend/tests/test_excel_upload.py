import io
import zipfile

from openpyxl import Workbook

from app.services.upload_service import _parse_excel, _parse_image_zip, IMAGE_EXTENSIONS


def _xlsx_bytes(rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "labels"
    for row in rows:
        sheet.append(row)
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def test_standalone_xlsx_profiles_labels_and_classes():
    content = _xlsx_bytes([
        ["sample_id", "image_file", "current_label"],
        ["s1", "cat1.jpg", "cat"],
        ["s2", "cat2.jpg", "cat"],
        ["s3", "dog1.jpg", "dog"],
    ])
    result = _parse_excel(content, "labels.xlsx")
    assert result["samples"] == 3
    assert result["classes"] == 2
    assert result["class_distribution"] == {"cat": 2, "dog": 1}


def test_image_zip_accepts_xlsx_manifest_and_bmp_tiff_images(tmp_path):
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("images/cat/cat1.bmp", b"fake")
        archive.writestr("images/dog/dog1.tiff", b"fake")
        archive.writestr("images/bottle/bottle1.jpg", b"fake")
        xlsx = _xlsx_bytes([
            ["sample_id", "image_file", "current_label"],
            ["s1", "images/cat/cat1.bmp", "cat"],
            ["s2", "images/dog/dog1.tiff", "dog"],
            ["s3", "images/bottle/bottle1.jpg", "bottle"],
        ])
        archive.writestr("labels.xlsx", xlsx)

    result = _parse_image_zip(content.getvalue(), tmp_path / "extract")
    assert result["samples"] == 3
    assert result["classes"] == 3
    assert result["class_distribution"] == {"cat": 1, "dog": 1, "bottle": 1}
    assert len(result["image_records"]) == 3


def test_extended_image_formats_are_registered():
    assert {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}.issubset(IMAGE_EXTENSIONS)
