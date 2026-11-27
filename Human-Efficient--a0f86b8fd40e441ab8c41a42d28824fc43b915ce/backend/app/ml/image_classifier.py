from __future__ import annotations

import json
import random
import shutil
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, UnidentifiedImageError


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".jfif"}
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def _torch_imports():
    try:
        import torch
        import torch.nn as nn
        from torch.utils.data import DataLoader, Dataset
        from torchvision import models, transforms
        return torch, nn, Dataset, DataLoader, models, transforms
    except Exception as exc:
        raise RuntimeError(
            "PyTorch/torchvision could not be imported. "
            "Activate the backend virtual environment and run `pip install -r requirements.txt`. "
            f"Original error: {exc}"
        ) from exc


class LabeledImageDataset:
    def __init__(self, records: list[dict[str, str]], label_to_idx: dict[str, int], transform):
        self.records = records
        self.label_to_idx = label_to_idx
        self.transform = transform

    def __len__(self):
        return len(self.records)

    def __getitem__(self, index: int):
        row = self.records[index]
        try:
            image = Image.open(row["image_path"]).convert("RGB")
        except (FileNotFoundError, UnidentifiedImageError, OSError) as exc:
            raise RuntimeError(f"Unable to read image for sample {row['sample_id']}: {row['image_path']}") from exc
        tensor = self.transform(image)
        label = self.label_to_idx[row["label"]]
        return tensor, label, row["sample_id"]


def _new_resnet(num_classes: int, *, weights=None):
    _, nn, _, _, models, _ = _torch_imports()
    model = models.resnet18(weights=weights)
    for param in model.parameters():
        param.requires_grad = False
    # Keep the broad pretrained representation, but fine-tune the final residual
    # block as well as the classifier so the model can adapt to the uploaded domain.
    for param in model.layer4.parameters():
        param.requires_grad = True
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model


def _make_model(
    num_classes: int,
    *,
    pretrained: bool,
    parent_checkpoint: dict[str, Any] | None = None,
    label_catalog: list[str] | None = None,
):
    torch, _, _, _, models, _ = _torch_imports()
    labels = list(label_catalog or [])

    if parent_checkpoint is not None:
        # Reuse the broad visual backbone and preserve parent classifier rows for
        # classes that already exist. New class rows start from the standard
        # ResNet initialization. This is incremental task expansion rather than
        # pretending a new class was learned from nothing.
        model = _new_resnet(num_classes, weights=None)
        parent_labels = list(parent_checkpoint.get("labels") or [])
        parent_state = parent_checkpoint.get("state_dict") or {}
        current_state = model.state_dict()
        for key, value in parent_state.items():
            if key.startswith("fc."):
                continue
            if key in current_state and current_state[key].shape == value.shape:
                current_state[key] = value
        model.load_state_dict(current_state)
        with torch.no_grad():
            old_weight = parent_state.get("fc.weight")
            old_bias = parent_state.get("fc.bias")
            if old_weight is not None and old_bias is not None:
                label_to_parent = {label: idx for idx, label in enumerate(parent_labels)}
                for idx, label in enumerate(labels):
                    parent_idx = label_to_parent.get(label)
                    if parent_idx is not None and parent_idx < old_weight.shape[0]:
                        model.fc.weight[idx].copy_(old_weight[parent_idx])
                        model.fc.bias[idx].copy_(old_bias[parent_idx])
        weights = None
    elif pretrained:
        try:
            weights = models.ResNet18_Weights.DEFAULT
            model = _new_resnet(num_classes, weights=weights)
        except Exception as exc:
            raise RuntimeError(
                "The pretrained ResNet-18 weights could not be loaded. "
                "The first training run needs internet access so torchvision can download "
                "the ImageNet weights. After that, the weights are cached locally. "
                f"Original error: {exc}"
            ) from exc
    else:
        weights = None
        model = _new_resnet(num_classes, weights=None)
    return model, weights


def _set_seed(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch, _, _, _, _, _ = _torch_imports()
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _transforms():
    _, _, _, _, _, transforms = _torch_imports()
    train_transform = transforms.Compose(
        [
            transforms.Resize(256),
            transforms.RandomResizedCrop(224, scale=(0.8, 1.0)),
            transforms.RandomHorizontalFlip(),
            transforms.ColorJitter(brightness=0.12, contrast=0.12, saturation=0.12),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        ]
    )
    eval_transform = transforms.Compose(
        [
            transforms.Resize(256),
            transforms.CenterCrop(224),
            transforms.ToTensor(),
            transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
        ]
    )
    return train_transform, eval_transform


def _load_checkpoint(model_path: str | Path) -> dict[str, Any]:
    torch, _, _, _, _, _ = _torch_imports()
    return torch.load(model_path, map_location="cpu", weights_only=False)


def _train_model_once(
    train_records: list[dict[str, str]],
    labels: list[str],
    *,
    epochs: int,
    batch_size: int,
    learning_rate: float,
    parent_checkpoint: dict[str, Any] | None = None,
) -> Any:
    torch, nn, _, DataLoader, _, _ = _torch_imports()
    label_to_idx = {label: idx for idx, label in enumerate(labels)}
    train_transform, _ = _transforms()
    ds = LabeledImageDataset(train_records, label_to_idx, train_transform)
    loader = DataLoader(ds, batch_size=max(1, min(int(batch_size), len(ds))), shuffle=True, num_workers=0)
    model, _weights = _make_model(
        len(labels),
        pretrained=parent_checkpoint is None,
        parent_checkpoint=parent_checkpoint,
        label_catalog=labels,
    )
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    criterion = nn.CrossEntropyLoss()
    trainable_backbone = [p for p in model.layer4.parameters() if p.requires_grad]
    optimizer = torch.optim.Adam(
        [
            {"params": trainable_backbone, "lr": float(learning_rate) * 0.1},
            {"params": model.fc.parameters(), "lr": float(learning_rate)},
        ]
    )
    for _epoch in range(max(1, min(int(epochs), 20))):
        model.train()
        for images, targets, _ in loader:
            images, targets = images.to(device), targets.to(device)
            optimizer.zero_grad(set_to_none=True)
            logits = model(images)
            loss = criterion(logits, targets)
            loss.backward()
            optimizer.step()
    return model, device


def _classification_metrics(
    targets: list[int],
    preds: list[int],
    labels: list[str],
    *,
    evaluation_labels: list[str] | None = None,
) -> dict[str, Any]:
    """Calculate metrics for labels represented by the uploaded task.

    A continually expanded model can contain parent-only classes that are not
    present in the current dataset. Those classes must stay in the model head
    and registry, but they must not be treated as zero-support classes in the
    current dataset's evaluation metrics.
    """
    metric_labels = list(evaluation_labels or labels)
    label_to_idx = {label: idx for idx, label in enumerate(labels)}
    metric_indices = [label_to_idx[label] for label in metric_labels if label in label_to_idx]
    if not metric_indices:
        metric_indices = list(range(len(labels)))
        metric_labels = list(labels)

    try:
        from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score

        accuracy = float(accuracy_score(targets, preds)) if targets else 0.0
        macro_f1 = float(
            f1_score(targets, preds, labels=metric_indices, average="macro", zero_division=0)
        ) if targets else 0.0
        precision = float(
            precision_score(targets, preds, labels=metric_indices, average="macro", zero_division=0)
        ) if targets else 0.0
        recall = float(
            recall_score(targets, preds, labels=metric_indices, average="macro", zero_division=0)
        ) if targets else 0.0
        cm = (
            confusion_matrix(targets, preds, labels=metric_indices)
            if targets
            else np.zeros((len(metric_indices), len(metric_indices)), dtype=int)
        )
    except Exception:
        accuracy = sum(int(a == b) for a, b in zip(targets, preds)) / max(len(targets), 1)
        macro_f1 = precision = recall = 0.0
        cm = np.zeros((len(metric_indices), len(metric_indices)), dtype=int)

    per_class_accuracy: list[float] = []
    for model_class_idx in metric_indices:
        denom = sum(1 for target in targets if target == model_class_idx)
        correct = sum(1 for target, pred in zip(targets, preds) if target == model_class_idx and pred == model_class_idx)
        per_class_accuracy.append(float(correct / denom) if denom else 0.0)
    class_gap = float(max(per_class_accuracy) - min(per_class_accuracy)) if per_class_accuracy else 0.0
    return {
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "precision": precision,
        "recall": recall,
        "class_gap": class_gap,
        "confusion_matrix": cm.tolist(),
        "per_class_accuracy": per_class_accuracy,
        "metric_labels": metric_labels,
        "model_labels": list(labels),
    }


def train_classifier(
    records: list[dict[str, str]],
    output_dir: Path,
    version: str,
    epochs: int = 3,
    batch_size: int = 16,
    learning_rate: float = 1e-3,
    *,
    label_catalog: list[str] | None = None,
    parent_model_path: str | None = None,
    progress_callback=None,
) -> dict[str, Any]:
    torch, nn, _, DataLoader, _, _ = _torch_imports()

    if len(records) < 2:
        raise ValueError("At least 2 labeled images are required to train a classifier.")

    dataset_labels = sorted({str(r["label"]).strip() for r in records if str(r.get("label", "")).strip()})
    if len(dataset_labels) < 2:
        raise ValueError("At least 2 distinct classes are required to train a classifier.")

    labels = sorted(set(label_catalog or dataset_labels))
    if not labels or any(not label.strip() for label in labels):
        raise ValueError("The class catalog contains an empty class name.")

    per_class: dict[str, int] = {label: 0 for label in dataset_labels}
    for record in records:
        label = str(record.get("label", "")).strip()
        if label not in per_class:
            raise ValueError(f"Unknown label encountered during training: {label!r}")
        image_path = Path(record["image_path"])
        if not image_path.is_file():
            raise ValueError(f"Image file not found for sample {record['sample_id']}: {image_path}")
        per_class[label] += 1

    too_small = [label for label, count in per_class.items() if count < 2]
    if too_small:
        raise ValueError(
            "Each dataset class needs at least 2 images for training. "
            "Classes with fewer than 2 images: " + ", ".join(sorted(too_small))
        )

    _set_seed(42)
    label_to_idx = {label: idx for idx, label in enumerate(labels)}
    train_transform, eval_transform = _transforms()

    rng = np.random.default_rng(42)
    train_records: list[dict[str, str]] = []
    val_records: list[dict[str, str]] = []
    for label in dataset_labels:
        class_rows = list(r for r in records if r["label"] == label)
        rng.shuffle(class_rows)
        if len(class_rows) >= 5:
            val_count = max(1, int(round(len(class_rows) * 0.2)))
            val_records.extend(class_rows[:val_count])
            train_records.extend(class_rows[val_count:])
        else:
            train_records.extend(class_rows)

    if not train_records:
        raise ValueError("The training split is empty.")

    train_ds = LabeledImageDataset(train_records, label_to_idx, train_transform)
    eval_records = val_records if val_records else train_records
    eval_ds = LabeledImageDataset(eval_records, label_to_idx, eval_transform)
    effective_batch = max(1, min(int(batch_size), len(train_ds)))
    train_loader = DataLoader(train_ds, batch_size=effective_batch, shuffle=True, num_workers=0)
    eval_loader = DataLoader(eval_ds, batch_size=max(1, min(effective_batch, len(eval_ds))), shuffle=False, num_workers=0)

    parent_checkpoint = _load_checkpoint(parent_model_path) if parent_model_path else None
    model, weights = _make_model(
        len(labels),
        pretrained=parent_checkpoint is None,
        parent_checkpoint=parent_checkpoint,
        label_catalog=labels,
    )
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    criterion = nn.CrossEntropyLoss()
    trainable_backbone = [p for p in model.layer4.parameters() if p.requires_grad]
    optimizer = torch.optim.Adam(
        [
            {"params": trainable_backbone, "lr": float(learning_rate) * 0.1},
            {"params": model.fc.parameters(), "lr": float(learning_rate)},
        ]
    )

    started = time.perf_counter()
    history = []
    max_epochs = max(1, min(int(epochs), 20))
    if progress_callback:
        progress_callback(5)
    for epoch in range(max_epochs):
        model.train()
        running_loss = 0.0
        correct = 0
        total = 0
        for images, targets, _ in train_loader:
            images, targets = images.to(device), targets.to(device)
            optimizer.zero_grad(set_to_none=True)
            logits = model(images)
            loss = criterion(logits, targets)
            loss.backward()
            optimizer.step()
            running_loss += float(loss.item()) * targets.size(0)
            correct += int((logits.argmax(1) == targets).sum().item())
            total += int(targets.numel())
        history.append({"epoch": epoch + 1, "loss": running_loss / max(total, 1), "accuracy": correct / max(total, 1)})
        if progress_callback:
            # Reserve the first 70% for the actual ResNet training loop.
            progress_callback(5 + int(65 * (epoch + 1) / max_epochs))

    if progress_callback:
        progress_callback(72)
    training_time = time.perf_counter() - started
    model.eval()
    all_targets: list[int] = []
    all_preds: list[int] = []
    with torch.no_grad():
        for images, targets, _ in eval_loader:
            logits = model(images.to(device))
            all_preds.extend(logits.argmax(1).cpu().tolist())
            all_targets.extend(targets.tolist())
    metrics = _classification_metrics(all_targets, all_preds, labels, evaluation_labels=dataset_labels)

    output_dir.mkdir(parents=True, exist_ok=True)
    model_path = output_dir / "model.pt"
    config_path = output_dir / "classes.json"
    checkpoint = {
        "state_dict": model.state_dict(),
        "labels": labels,
        "dataset_labels": dataset_labels,
        "architecture": "ResNet-18",
        "version": version,
        "pretrained": bool(weights is not None or parent_checkpoint is not None),
        "parent_model": parent_model_path,
        "mean": IMAGENET_MEAN,
        "std": IMAGENET_STD,
    }
    torch.save(checkpoint, model_path)
    config_path.write_text(json.dumps({k: checkpoint[k] for k in checkpoint if k != "state_dict"}, indent=2), encoding="utf-8")

    return {
        "device": str(device),
        "model_path": str(model_path),
        "labels": labels,
        "dataset_labels": dataset_labels,
        "label_to_idx": label_to_idx,
        "training_time": training_time,
        "metrics": metrics,
        "history": history,
        "train_samples": len(train_records),
        "validation_samples": len(val_records),
        "pretrained": bool(weights is not None or parent_checkpoint is not None),
        "class_catalog_size": len(labels),
        "parent_model_used": bool(parent_checkpoint is not None),
    }


def load_model(model_path: str | Path):
    torch, _, _, _, _, transforms = _torch_imports()
    checkpoint = _load_checkpoint(model_path)
    labels = checkpoint["labels"]
    model, _ = _make_model(len(labels), pretrained=False, label_catalog=labels)
    model.load_state_dict(checkpoint["state_dict"])
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    model.eval()
    mean = tuple(checkpoint.get("mean", IMAGENET_MEAN))
    std = tuple(checkpoint.get("std", IMAGENET_STD))
    transform = transforms.Compose(
        [transforms.Resize(256), transforms.CenterCrop(224), transforms.ToTensor(), transforms.Normalize(mean=mean, std=std)]
    )
    return model, labels, transform, device


def predict_image(model_path: str | Path, image_path: str | Path, top_k: int = 3) -> dict[str, Any]:
    torch, _, _, _, _, _ = _torch_imports()
    model, labels, transform, device = load_model(model_path)
    try:
        image = Image.open(image_path).convert("RGB")
    except (FileNotFoundError, UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"Unable to read prediction image: {image_path}") from exc
    tensor = transform(image).unsqueeze(0).to(device)
    with torch.no_grad():
        logits = model(tensor)
        probabilities = torch.softmax(logits, dim=1)[0]
        values, indices = torch.topk(probabilities, k=min(top_k, len(labels)))
    top = [{"label": labels[int(i)], "confidence": float(v)} for v, i in zip(values.cpu(), indices.cpu())]
    return {"predicted_label": top[0]["label"], "confidence": top[0]["confidence"], "top_predictions": top, "device": str(device)}


def score_records(model_path: str | Path, records: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Score records with a completed model. Kept for new-image/model utilities.

    Noise detection uses generate_oof_scores instead, so this function's outputs are
    explicitly training-set predictions when used on the training dataset itself.
    """
    torch, _, _, _, _, _ = _torch_imports()
    model, labels, transform, device = load_model(model_path)
    scored: list[dict[str, Any]] = []
    criterion = torch.nn.CrossEntropyLoss(reduction="none")
    with torch.no_grad():
        for row in records:
            image_path = Path(row["image_path"])
            if not image_path.is_file():
                continue
            try:
                image = Image.open(image_path).convert("RGB")
            except (FileNotFoundError, UnidentifiedImageError, OSError):
                continue
            tensor = transform(image).unsqueeze(0).to(device)
            logits = model(tensor)
            probs = torch.softmax(logits, dim=1)
            values, indices = torch.topk(probs[0], k=min(3, len(labels)))
            conf = float(values[0].item())
            pred_idx = int(indices[0].item())
            target_idx = labels.index(row["label"]) if row.get("label") in labels else None
            loss = float(criterion(logits, torch.tensor([target_idx], device=device)).item()) if target_idx is not None else 0.0
            uncertainty = 1.0 - conf
            margin = float(values[0].item() - values[1].item()) if len(values) > 1 else conf
            disagreement = 1.0 if target_idx is not None and pred_idx != target_idx else 0.0
            suspicion = min(1.0, 0.35 * (1.0 - np.exp(-loss)) + 0.30 * uncertainty + 0.35 * disagreement)
            scored.append({
                "sample_id": row["sample_id"],
                "predicted_label": labels[pred_idx],
                "confidence": conf,
                "loss": loss,
                "uncertainty": uncertainty,
                "suspicion_score": float(suspicion),
                "top_margin": margin,
                "prediction_source": "training_set",
                "priority": "high" if suspicion >= 0.65 else "medium" if suspicion >= 0.35 else "low",
                "priority_reason": "Training-set disagreement evidence; not suitable as final noise proof",
            })
    if not scored:
        raise RuntimeError("The trained model could not score any dataset images.")
    return scored


def _predict_fold(model, device, transform, validation_records, labels):
    torch, _, _, DataLoader, _, _ = _torch_imports()
    label_to_idx = {label: idx for idx, label in enumerate(labels)}
    ds = LabeledImageDataset(validation_records, label_to_idx, transform)
    loader = DataLoader(ds, batch_size=max(1, min(32, len(ds))), shuffle=False, num_workers=0)
    criterion = torch.nn.CrossEntropyLoss(reduction="none")
    output = []
    model.eval()
    with torch.no_grad():
        for images, targets, sample_ids in loader:
            logits = model(images.to(device))
            probs = torch.softmax(logits, dim=1)
            values, indices = torch.topk(probs, k=min(3, len(labels)), dim=1)
            losses = criterion(logits, targets.to(device))
            for i, sample_id in enumerate(sample_ids):
                confidence = float(values[i, 0].item())
                pred_idx = int(indices[i, 0].item())
                margin = float(values[i, 0].item() - values[i, 1].item()) if values.shape[1] > 1 else confidence
                output.append(
                    {
                        "sample_id": sample_id,
                        "predicted_label": labels[pred_idx],
                        "confidence": confidence,
                        "loss": float(losses[i].item()),
                        "uncertainty": 1.0 - confidence,
                        "top_margin": margin,
                    }
                )
    return output


def generate_oof_scores(
    records: list[dict[str, str]],
    *,
    epochs: int = 2,
    batch_size: int = 16,
    learning_rate: float = 1e-3,
    max_folds: int = 3,
) -> dict[str, Any]:
    """Generate out-of-fold predictions so each image is scored by a model that did not train on it."""
    labels = sorted({str(r["label"]).strip() for r in records if str(r.get("label", "")).strip()})
    per_class = {label: sum(1 for r in records if r["label"] == label) for label in labels}
    min_count = min(per_class.values()) if per_class else 0
    if len(labels) < 2 or min_count < 2:
        return {
            "status": "unavailable",
            "prediction_source": "training_set",
            "reason": "At least two examples per class are required for out-of-fold scoring.",
            "scores": {},
            "folds": 0,
        }

    from sklearn.model_selection import StratifiedKFold

    n_splits = min(int(max_folds), int(min_count))
    if n_splits < 2:
        return {
            "status": "unavailable",
            "prediction_source": "training_set",
            "reason": "Insufficient per-class examples for held-out noise detection.",
            "scores": {},
            "folds": 0,
        }

    _set_seed(41)
    y = [r["label"] for r in records]
    splitter = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=41)
    _, eval_transform = _transforms()
    scores: dict[str, dict[str, Any]] = {}
    fold_count = 0
    fold_epochs = max(1, min(int(epochs), 3))
    for fold_number, (train_idx, val_idx) in enumerate(splitter.split(np.zeros(len(records)), y), start=1):
        train_records = [records[i] for i in train_idx]
        validation_records = [records[i] for i in val_idx]
        model, device = _train_model_once(
            train_records,
            labels,
            epochs=fold_epochs,
            batch_size=batch_size,
            learning_rate=learning_rate,
        )
        fold_scores = _predict_fold(model, device, eval_transform, validation_records, labels)
        for row in fold_scores:
            row["prediction_source"] = "out_of_fold"
            row["oof_fold"] = fold_number
            scores[row["sample_id"]] = row
        fold_count = fold_number
        # Explicitly free fold model before the next fold for CPU-safe local usage.
        del model
        if torch_is_cuda():
            torch, _, _, _, _, _ = _torch_imports()
            torch.cuda.empty_cache()

    if len(scores) != len(records):
        return {
            "status": "partial",
            "prediction_source": "out_of_fold",
            "reason": f"Only {len(scores)} of {len(records)} samples received out-of-fold predictions.",
            "scores": scores,
            "folds": fold_count,
        }
    return {"status": "completed", "prediction_source": "out_of_fold", "reason": "Each sample was predicted by a model that did not train on that sample.", "scores": scores, "folds": fold_count}


def torch_is_cuda() -> bool:
    try:
        torch, _, _, _, _, _ = _torch_imports()
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def compute_neighbor_support(
    records: list[dict[str, str]],
    *,
    max_neighbors: int = 5,
    target_labels: dict[str, str] | None = None,
) -> dict[str, float]:
    """Use the pretrained backbone as a label-independent visual representation.

    Neighbour support is computed without using a sample's own label. It is a
    second evidence channel alongside out-of-fold classification evidence.
    """
    if len(records) < 2:
        return {r["sample_id"]: 0.0 for r in records}
    torch, _, _, DataLoader, _, _ = _torch_imports()
    try:
        from torchvision import models
        weights = models.ResNet18_Weights.DEFAULT
        backbone = models.resnet18(weights=weights)
    except Exception as exc:
        raise RuntimeError(f"Pretrained visual representation unavailable: {exc}") from exc
    backbone.fc = torch.nn.Identity()
    for parameter in backbone.parameters():
        parameter.requires_grad = False
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    backbone.to(device)
    _, eval_transform = _transforms()
    label_order = [r["label"] for r in records]
    ds = LabeledImageDataset(records, {label: i for i, label in enumerate(sorted(set(label_order)))}, eval_transform)
    loader = DataLoader(ds, batch_size=max(1, min(32, len(ds))), shuffle=False, num_workers=0)
    embeddings: dict[str, np.ndarray] = {}
    with torch.no_grad():
        for images, _targets, sample_ids in loader:
            vector = backbone(images.to(device)).detach().cpu().numpy()
            vector = vector / np.maximum(np.linalg.norm(vector, axis=1, keepdims=True), 1e-12)
            for idx, sample_id in enumerate(sample_ids):
                embeddings[sample_id] = vector[idx]
    support: dict[str, float] = {}
    ids = [r["sample_id"] for r in records]
    for sample_id in ids:
        vec = embeddings[sample_id]
        similarities = []
        for other_id in ids:
            if other_id == sample_id:
                continue
            sim = float(np.dot(vec, embeddings[other_id]))
            similarities.append((sim, other_id))
        similarities.sort(reverse=True)
        neighbours = similarities[: min(max_neighbors, len(similarities))]
        if not neighbours:
            support[sample_id] = 0.0
            continue
        neighbour_labels = [next(r["label"] for r in records if r["sample_id"] == oid) for _, oid in neighbours]
        target_label = (target_labels or {}).get(sample_id)
        if target_label is None:
            target_label = max(set(neighbour_labels), key=neighbour_labels.count)
        support[sample_id] = float(neighbour_labels.count(target_label) / len(neighbour_labels))
    return support


def build_noise_evidence(
    records: list[dict[str, str]],
    oof_payload: dict[str, Any],
    neighbour_support: dict[str, float],
) -> list[dict[str, Any]]:
    scores = oof_payload.get("scores", {})
    oof_available = oof_payload.get("status") in {"completed", "partial"}
    output: list[dict[str, Any]] = []
    for record in records:
        raw = scores.get(record["sample_id"])
        if raw is None:
            raw = {
                "sample_id": record["sample_id"],
                "predicted_label": record["label"],
                "confidence": 0.0,
                "loss": 0.0,
                "uncertainty": 1.0,
                "top_margin": 0.0,
            }
        current = record["label"]
        prediction = raw["predicted_label"]
        disagreement = float(prediction != current)
        loss_norm = float(1.0 - np.exp(-max(0.0, float(raw.get("loss", 0.0)))))
        uncertainty = float(raw.get("uncertainty", 1.0))
        confidence = float(raw.get("confidence", 0.0))
        neighbour = float(neighbour_support.get(record["sample_id"], 0.0))
        # Neighbour support is computed against the model's proposed label, not
        # the current label. That makes it a positive corroborating signal for
        # disagreement rather than a source of circularity.
        suspicion = float(
            np.clip(
                0.40 * loss_norm
                + 0.20 * uncertainty
                + 0.30 * disagreement
                + 0.10 * neighbour,
                0.0,
                1.0,
            )
        )
        safe = (
            disagreement == 0.0
            and confidence >= 0.85
            and uncertainty <= 0.20
            and neighbour >= 0.60
            and oof_available
        )
        auto_candidate = (
            disagreement == 1.0
            and oof_available
            and confidence >= 0.93
            and raw.get("top_margin", 0.0) >= 0.25
            and suspicion >= 0.65
            and neighbour >= 0.60
        )
        human = (not safe and (suspicion >= 0.45 or disagreement == 1.0))
        band = "safe" if safe else "auto_correct_candidate" if auto_candidate else "human_review" if human else "monitor"
        if auto_candidate:
            reason = "Out-of-fold disagreement + high confidence + target-label visual-neighbour support"
        elif safe:
            reason = "Out-of-fold agreement with high confidence"
        elif disagreement:
            reason = "Out-of-fold disagreement requires cautious review"
        else:
            reason = "Uncertainty remains after out-of-fold scoring"
        output.append(
            {
                **raw,
                "current_label": current,
                "suspicion_score": suspicion,
                "neighbor_support": neighbour,
                "decision_band": band,
                "selection_reason": reason,
                "priority": "high" if suspicion >= 0.65 else "medium" if suspicion >= 0.45 else "low",
                "prediction_source": raw.get("prediction_source", "training_set"),
            }
        )
    return output


def recheck_auto_corrections(
    records: list[dict[str, str]],
    corrections: list[dict[str, Any]],
    *,
    epochs: int = 2,
    batch_size: int = 16,
    learning_rate: float = 1e-3,
) -> dict[str, dict[str, Any]]:
    if not corrections:
        return {}
    proposed_map = {
        item["sample_id"]: item.get("proposed_label", item.get("predicted_label"))
        for item in corrections
        if item.get("proposed_label", item.get("predicted_label"))
    }
    provisional = [dict(r, label=proposed_map.get(r["sample_id"], r["label"])) for r in records]
    oof = generate_oof_scores(provisional, epochs=epochs, batch_size=batch_size, learning_rate=learning_rate, max_folds=2)
    if not oof.get("scores"):
        return {item["sample_id"]: {"status": "unavailable", "reason": oof.get("reason", "Recheck unavailable")} for item in corrections}
    neighbours = compute_neighbor_support(provisional, target_labels=proposed_map)
    result: dict[str, dict[str, Any]] = {}
    for item in corrections:
        sample_id = item["sample_id"]
        score = oof["scores"].get(sample_id)
        if not score:
            result[sample_id] = {"status": "unavailable", "reason": "No recheck prediction was produced."}
            continue
        support = float(neighbours.get(sample_id, 0.0))
        proposed_label = item.get("proposed_label", item.get("predicted_label"))
        ok = score["predicted_label"] == proposed_label and float(score["confidence"]) >= 0.80 and support >= 0.60
        result[sample_id] = {
            "status": "confirmed" if ok else "needs_human",
            "prediction": score["predicted_label"],
            "confidence": float(score["confidence"]),
            "neighborSupport": support,
            "reason": "Post-correction out-of-fold recheck agrees." if ok else "Post-correction recheck remains uncertain or disagrees.",
        }
    return result


def image_net_familiarity(class_name: str) -> dict[str, Any]:
    """Conservative lexical familiarity check against the pretrained ImageNet label vocabulary.

    This is a *familiarity hint*, not a ground-truth classifier and not an automatic
    semantic relabeler. Exact/near lexical matches are surfaced for transparency.
    """
    normalized = " ".join(str(class_name).lower().replace("_", " ").replace("-", " ").split())
    try:
        _, _, _, _, models, _ = _torch_imports()
        categories = [str(x).lower() for x in (models.ResNet18_Weights.DEFAULT.meta.get("categories") or [])]
    except Exception:
        categories = []
    if not normalized or not categories:
        return {"status": "unavailable", "matches": []}
    tokens = set(normalized.split())
    exact = [name for name in categories if name == normalized]
    near = [name for name in categories if tokens and tokens.intersection(set(name.replace(",", " ").split()))]
    matches = exact[:3] or near[:3]
    return {"status": "exact" if exact else "lexical_hint" if near else "unknown", "matches": matches}
