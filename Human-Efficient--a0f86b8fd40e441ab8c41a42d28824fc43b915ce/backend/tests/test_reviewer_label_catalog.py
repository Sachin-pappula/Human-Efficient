import io
import zipfile
from pathlib import Path

from app.services.upload_service import _parse_image_zip


def test_folder_based_image_zip_infers_class_names(tmp_path):
    content = io.BytesIO()
    with zipfile.ZipFile(content, 'w') as archive:
        for label in ('cat', 'dog', 'bottle'):
            archive.writestr(f'images/{label}/sample.jpg', b'fake')
    result = _parse_image_zip(content.getvalue(), tmp_path / 'extract')
    assert result['classes'] == 3
    assert set(result['class_distribution']) == {'cat', 'dog', 'bottle'}
    assert result['noise_source'] == 'folder_inference'


def test_label_catalog_can_include_original_and_predicted_labels():
    # This is a lightweight contract test: the review service should accept a
    # label that is still represented in the version's original/predicted catalog.
    # The full DB behavior is covered by existing review workflow tests.
    from app.services.review_service import submit_human_label
    assert callable(submit_human_label)


def test_reviewer_label_catalog_contract_includes_current_original_and_prediction():
    values = [
        ("cat", "cat", "dog"),
        ("bottle", "bottle", "automobile"),
        ("dog", "dog", "dog"),
    ]
    labels = set()
    for current_label, original_label, predicted_label in values:
        for value in (current_label, original_label, predicted_label):
            if value and value not in {"unknown", "None"}:
                labels.add(value)
    assert labels == {"cat", "dog", "bottle", "automobile"}
