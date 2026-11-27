from __future__ import annotations

from pathlib import Path

DEMO_DATASET_ID = "ds-cifar10"
DEMO_IMAGE_LABELS = {"airplane", "automobile"}


def demo_image_path(label: str | None) -> Path | None:
    if not label:
        return None
    normalized = label.strip().lower()
    if normalized not in DEMO_IMAGE_LABELS:
        return None
    backend_root = Path(__file__).resolve().parents[2]
    path = backend_root / "storage" / "demo_samples" / f"{normalized}.jpg"
    return path if path.exists() and path.is_file() else None


def effective_sample_image_path(sample) -> Path | None:
    """Return the persisted image when available, otherwise a realistic seeded-demo image."""
    if sample.storage_path:
        persisted = Path(sample.storage_path).resolve()
        if persisted.exists() and persisted.is_file():
            return persisted
    version = getattr(sample, "dataset_version", None)
    dataset_id = getattr(version, "dataset_id", None) if version else None
    if dataset_id == DEMO_DATASET_ID:
        return demo_image_path(sample.current_label or sample.original_label)
    return None


def effective_sample_image_url(sample) -> str | None:
    return f"/api/samples/{sample.id}/image" if effective_sample_image_path(sample) else None
