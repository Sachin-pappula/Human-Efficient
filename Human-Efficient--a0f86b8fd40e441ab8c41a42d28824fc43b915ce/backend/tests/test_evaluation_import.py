from app.api.routes.evaluation import _normalise_payload


def test_normalise_evaluation_payload_aliases():
    payload = _normalise_payload({
        "model_version": "ResNet-18 V3",
        "dataset_version_id": "dv-1",
        "accuracy": 0.82,
        "macroF1": 0.81,
        "precision": 0.83,
        "recall": 0.80,
        "classGap": 0.20,
        "review_effort": 100,
        "compute_time": 12.5,
        "perClass": [{"classId": 0, "className": "cat", "accuracy": 0.8, "precision": 0.8, "recall": 0.8, "f1": 0.8}],
    })
    assert payload["version"] == "ResNet-18 V3"
    assert payload["dataset_version_id"] == "dv-1"
    assert payload["macro_f1"] == 0.81
    assert payload["class_gap"] == 0.20
    assert payload["review_effort"] == 100
    assert payload["per_class"][0]["className"] == "cat"


def test_evaluation_payload_defaults_status_and_dataset():
    payload = _normalise_payload({
        "model_version": "ResNet-18 V2",
        "dataset_version_id": "dv-2",
        "accuracy": 0.77,
    })
    assert payload["status"] == "completed"
    assert payload["dataset_version_id"] == "dv-2"
    assert payload["accuracy"] == 0.77
