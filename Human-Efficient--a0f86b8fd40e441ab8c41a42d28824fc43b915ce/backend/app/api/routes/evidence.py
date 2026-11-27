from __future__ import annotations

import csv
import io
import json
import math
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import (
    Dataset,
    DatasetSample,
    DatasetVersion,
    ProcessingJob,
    ReviewQueueItem,
    ReviewRound,
    SampleEvidence,
    AdaptiveSelection,
    Review,
)

router = APIRouter(prefix="/evidence", tags=["evidence"])

EVIDENCE_FIELDS = (
    "confidence",
    "loss",
    "uncertainty",
    "suspicion_score",
    "influence_score",
    "diversity_score",
)
RANK_FIELDS = {"suspicion_score", "loss", "uncertainty", "influence_score", "diversity_score"}


def recommended_review_budget(sample_count: int) -> int:
    """Default human-review budget: about 10% of scored samples, capped at 500.

    The model can score the entire dataset, but only the highest-risk subset is sent
    to a human reviewer. A minimum of one sample is used for very small datasets.
    """
    n = max(0, int(sample_count or 0))
    if n == 0:
        return 0
    return min(n, max(1, min(500, math.ceil(n * 0.10))))


def recommended_candidate_pool_size(sample_count: int, review_budget: int | None = None) -> int:
    """Default Stage-1 candidate pool: up to 5x the human budget, at least 20 when possible."""
    n = max(0, int(sample_count or 0))
    if n == 0:
        return 0
    budget = review_budget if review_budget and review_budget > 0 else recommended_review_budget(n)
    return min(n, max(budget * 5, min(20, n)))


def _float(row: dict[str, Any], key: str, default: float = 0.0) -> float:
    value = row.get(key, default)
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value for {key}: {value!r}") from exc


def _scalar(value: Any) -> Any:
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray) and value.ndim == 0:
        return value.item()
    return value


def _records_from_upload(content: bytes, filename: str) -> list[dict[str, Any]]:
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        text = content.decode("utf-8-sig")
        return [dict(row) for row in csv.DictReader(io.StringIO(text))]
    if ext == ".json":
        data = json.loads(content.decode("utf-8"))
        if not isinstance(data, list):
            raise ValueError("Evidence JSON must contain a top-level array.")
        return [dict(item) for item in data]
    raise ValueError("Evidence file must be CSV or JSON.")


def _records_from_npz(content: bytes, filename: str) -> tuple[list[dict[str, Any]], str]:
    with np.load(io.BytesIO(content), allow_pickle=False) as data:
        keys = set(data.files)
        if "sample_id" not in keys:
            raise ValueError(f"{filename}: NPZ must contain a sample_id array.")

        ids = [_scalar(x) for x in data["sample_id"]]
        records: dict[str, dict[str, Any]] = {}
        for raw_id in ids:
            sid = str(raw_id).strip()
            records[sid] = {"sample_id": sid}

        def add_array(key: str, out_key: str) -> None:
            if key not in keys:
                return
            values = data[key]
            if len(values) != len(ids):
                raise ValueError(f"{filename}: {key} length does not match sample_id length.")
            for sid, value in zip(ids, values):
                records[str(sid).strip()][out_key] = _scalar(value)

        add_array("confidence", "confidence")
        add_array("loss", "loss")
        add_array("uncertainty", "uncertainty")
        add_array("suspicion_score", "suspicion_score")
        add_array("influence_score", "influence_score")
        add_array("normalized_influence_score", "influence_score")
        add_array("diversity_score", "diversity_score")
        add_array("predicted_label", "predicted_label")
        add_array("current_noisy_label", "current_noisy_label")

        # Phase-4 stores the ranking position; retain it as a non-scoring trace field.
        add_array("rank_position", "source_rank")
        add_array("selected_order", "source_rank")

        if not any(field in keys for field in EVIDENCE_FIELDS):
            raise ValueError(
                f"{filename}: supported evidence arrays were not found. Expected one or more of: {', '.join(EVIDENCE_FIELDS)}"
            )

        phase = "NPZ evidence artifact"
        if "embeddings" in keys and "probabilities" in keys:
            phase = "Phase 2 sample evidence"
        elif "suspicion_score" in keys:
            phase = "Phase 4 suspicion evidence"
        elif "influence_score" in keys or "normalized_influence_score" in keys:
            phase = "Phase 5 influence evidence"
        elif "diversity_score" in keys:
            phase = "Phase 6 diversity evidence"
        return list(records.values()), phase


def _priority(rank: int) -> str:
    if rank <= 10:
        return "HIGH"
    if rank <= 25:
        return "MEDIUM"
    return "LOW"


def _normalise_sample_key(value: Any) -> str:
    text = str(value).strip()
    if not text:
        return ""
    exact = text.lower()
    m = re.match(r"^([a-z_-]*?)(0*)(\d+)$", exact)
    if m:
        prefix, _zeros, digits = m.groups()
        return f"{prefix}:{int(digits)}"
    return exact


def _match_records(version: DatasetVersion, records: list[dict[str, Any]]) -> list[tuple[DatasetSample, dict[str, Any]]]:
    by_internal = {s.id: s for s in version.samples}
    by_original = {s.original_sample_id: s for s in version.samples}
    by_normalised = {}
    for sample in version.samples:
        for value in (sample.id, sample.original_sample_id):
            key = _normalise_sample_key(value)
            if key:
                by_normalised.setdefault(key, sample)

    matched: list[tuple[DatasetSample, dict[str, Any]]] = []
    for row in records:
        sid = str(row.get("sample_id") or row.get("id") or row.get("original_sample_id") or "").strip()
        sample = by_internal.get(sid) or by_original.get(sid) or by_normalised.get(_normalise_sample_key(sid))
        if not sample:
            raise ValueError(f"Sample not found in dataset: {sid}")
        matched.append((sample, row))
    return matched


def _apply_records_to_samples(matched: list[tuple[DatasetSample, dict[str, Any]]], db: Session) -> None:
    for sample, row in matched:
        evidence = sample.evidence or SampleEvidence(sample_id=sample.id)
        for key in EVIDENCE_FIELDS:
            if key in row and row[key] not in (None, ""):
                setattr(evidence, key, _float(row, key, getattr(evidence, key, 0.0)))

        predicted = str(row.get("predicted_label") or "").strip()
        if predicted:
            sample.predicted_label = predicted

        evidence.priority = "unscored"
        evidence.priority_rank = 0
        evidence.selection_reason = "Awaiting candidate ranking"
        if sample.evidence is None:
            db.add(evidence)



def _normalise(values: list[float], higher_is_better: bool = True) -> list[float]:
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi == lo:
        return [0.5 for _ in values]
    if higher_is_better:
        return [(v - lo) / (hi - lo) for v in values]
    return [(hi - v) / (hi - lo) for v in values]


def _adaptive_candidate_pool(samples: list[DatasetSample], candidate_pool_size: int) -> tuple[list[DatasetSample], str]:
    available = list(samples)
    suspicion = [float(s.evidence.suspicion_score or 0.0) for s in available]
    loss = [float(s.evidence.loss or 0.0) for s in available]
    uncertainty = [float(s.evidence.uncertainty or 0.0) for s in available]
    confidence = [float(s.evidence.confidence or 0.0) for s in available]
    if any(v != 0.0 for v in suspicion):
        key_name, values, reverse = 'suspicion_score', suspicion, True
    elif any(v != 0.0 for v in loss):
        key_name, values, reverse = 'loss', loss, True
    elif any(v != 0.0 for v in uncertainty):
        key_name, values, reverse = 'uncertainty', uncertainty, True
    elif any(v != 0.0 for v in confidence):
        key_name, values, reverse = 'confidence', confidence, False
    else:
        raise ValueError('Adaptive prioritization requires candidate-detector evidence (suspicion, loss, uncertainty, or confidence).')
    ranked = sorted(zip(available, values), key=lambda pair: pair[1], reverse=reverse)
    return [sample for sample, _ in ranked[: max(1, min(candidate_pool_size, len(ranked)))]], key_name


def _previous_feedback(db: Session, version: DatasetVersion) -> dict[str, float]:
    # Feedback uses completed prior review rounds for this version only. If no prior
    # human review exists, all subgroups start at a neutral 0.5 signal.
    round_ids = list(db.scalars(select(ReviewRound.id).where(ReviewRound.dataset_version_id == version.id)).all())
    if not round_ids:
        return {}
    rows = db.execute(
        select(DatasetSample.subgroup, Review.decision)
        .join(Review, Review.sample_id == DatasetSample.id)
        .where(DatasetSample.dataset_version_id == version.id)
    ).all()
    totals: dict[str, int] = {}
    corrected: dict[str, int] = {}
    for subgroup, decision in rows:
        subgroup = subgroup or 'unknown'
        totals[subgroup] = totals.get(subgroup, 0) + 1
        if decision == 'CORRECT':
            corrected[subgroup] = corrected.get(subgroup, 0) + 1
    return {k: (corrected.get(k, 0) / v if v else 0.5) for k, v in totals.items()}


def _adaptive_select(
    db: Session,
    dataset: Dataset,
    version: DatasetVersion,
    matched: list[tuple[DatasetSample, dict[str, Any]]],
    review_budget: int | None,
    candidate_pool_size: int | None,
) -> ReviewRound:
    samples = [sample for sample, _ in matched if sample.evidence is not None]
    if not samples:
        raise ValueError('No samples with model evidence are available for adaptive prioritization.')
    budget = review_budget if review_budget and review_budget > 0 else recommended_review_budget(len(samples))
    pool_size = candidate_pool_size if candidate_pool_size and candidate_pool_size > 0 else recommended_candidate_pool_size(len(samples), budget)
    pool, detector = _adaptive_candidate_pool(samples, pool_size)
    if budget > len(pool):
        budget = len(pool)

    base_values = []
    for sample in pool:
        e = sample.evidence
        if detector == 'suspicion_score': base_values.append(float(e.suspicion_score or 0.0))
        elif detector == 'loss': base_values.append(float(e.loss or 0.0))
        elif detector == 'uncertainty': base_values.append(float(e.uncertainty or 0.0))
        else: base_values.append(float(1.0 - (e.confidence or 0.0)))
    base_norm = _normalise(base_values, True)
    influence_values = [float(s.evidence.influence_score or 0.0) for s in pool]
    diversity_values = [float(s.evidence.diversity_score or 0.0) for s in pool]
    infl_available = any(v != 0.0 for v in influence_values)
    div_available = any(v != 0.0 for v in diversity_values)
    infl_norm = _normalise(influence_values, True) if infl_available else [0.0 for _ in pool]
    div_norm = _normalise(diversity_values, True) if div_available else [0.0 for _ in pool]
    feedback_map = _previous_feedback(db, version)
    feedback_norm = [feedback_map.get(s.subgroup or 'unknown', 0.5) for s in pool]

    # Only give weight to research signals that genuinely exist for this dataset.
    # This avoids treating fabricated/neutral influence or diversity values as evidence.
    weights = {"base": 0.65, "subgroup": 0.20, "feedback": 0.15, "influence": 0.0, "diversity": 0.0}
    if infl_available:
        weights["base"] -= 0.05
        weights["influence"] = 0.05
    if div_available:
        weights["base"] -= 0.05
        weights["diversity"] = 0.05

    # Greedy soft subgroup coverage: boost classes that are currently under-selected
    # relative to a uniform target, without imposing a hard cap.
    subgroup_counts: dict[str, int] = {}
    total_classes = max(1, len(set(s.subgroup or 'unknown' for s in pool)))
    selected: list[tuple[DatasetSample, float, float, float, float, float, float, str]] = []
    remaining = list(range(len(pool)))
    for rank in range(1, budget + 1):
        best_idx = None
        best_payload = None
        selected_total = len(selected)
        for idx in remaining:
            sample = pool[idx]
            subgroup = sample.subgroup or 'unknown'
            current_share = subgroup_counts.get(subgroup, 0) / max(1, selected_total)
            target_share = 1.0 / total_classes
            subgroup_component = max(0.0, min(1.0, (target_share - current_share) / max(target_share, 1e-9))) if selected_total else 1.0
            score = (
                weights["base"] * base_norm[idx]
                + weights["influence"] * infl_norm[idx]
                + weights["diversity"] * div_norm[idx]
                + weights["subgroup"] * subgroup_component
                + weights["feedback"] * feedback_norm[idx]
            )
            components = ["subgroup", "feedback"]
            if infl_available:
                components.insert(0, "influence")
            if div_available:
                components.insert(1 if infl_available else 0, "diversity")
            reason = (
                f'Stage 1 {detector.replace("_", " ")} candidate + Stage 2 adaptive re-ranking '
                f'({", ".join(components)})'
            )
            payload = (
                sample,
                score,
                weights["influence"] * infl_norm[idx],
                weights["diversity"] * div_norm[idx],
                weights["subgroup"] * subgroup_component,
                weights["feedback"] * feedback_norm[idx],
                subgroup_component,
                reason,
            )
            if best_payload is None or score > best_payload[1]:
                best_idx, best_payload = idx, payload
        if best_idx is None:
            break
        remaining.remove(best_idx)
        selected.append(best_payload)
        subgroup = best_payload[0].subgroup or 'unknown'
        subgroup_counts[subgroup] = subgroup_counts.get(subgroup, 0) + 1

    # Supersede prior active round for this dataset version; preserve its history.
    previous = db.scalars(select(ReviewRound).where(ReviewRound.dataset_version_id == version.id, ReviewRound.status.in_(['active', 'pending']))).all()
    for old in previous:
        old.status = 'superseded'

    rounds = db.scalars(select(ReviewRound).where(ReviewRound.dataset_version_id == version.id)).all()
    max_round = 0
    for r in rounds:
        try: max_round = max(max_round, int(str(r.round_number).lstrip('R')))
        except (TypeError, ValueError): pass
    round_row = ReviewRound(
        id=f'adapt-rr-{uuid.uuid4().hex[:24]}',
        dataset_version_id=version.id,
        round_number=f'R{max_round + 1}',
        status='active',
        selected_count=len(selected),
        candidate_pool_count=len(pool),
        reviewed_count=0,
        corrected_count=0,
        kept_count=0,
        disagreed_count=0,
    )
    db.add(round_row)
    db.flush()

    for rank, (sample, score, infl_c, div_c, sub_c, fb_c, _raw_sub, reason) in enumerate(selected, start=1):
        sample.review_status = 'pending'
        sample.evidence.priority_rank = rank
        sample.evidence.priority = _priority(rank)
        sample.evidence.selection_reason = reason
        db.add(ReviewQueueItem(
            id=f'adapt-rq-{uuid.uuid4().hex[:24]}',
            review_round_id=round_row.id,
            sample_id=sample.id,
            priority=sample.evidence.priority,
            rank=rank,
            queue_status='pending',
            priority_reason=reason,
        ))
        db.add(AdaptiveSelection(
            id=f'adapt-as-{uuid.uuid4().hex[:24]}',
            review_round_id=round_row.id,
            sample_id=sample.id,
            selection_rank=rank,
            score=score,
            selection_reason=reason,
            influence_component=infl_c,
            diversity_component=div_c,
            subgroup_component=sub_c,
            feedback_component=fb_c,
        ))

    db.add(ProcessingJob(
        id=f'adapt-job-{uuid.uuid4().hex[:24]}',
        dataset_id=dataset.id,
        job_type='candidate_scoring',
        status='completed',
        progress=100,
        started_at=datetime.now(timezone.utc).replace(tzinfo=None),
        completed_at=datetime.now(timezone.utc).replace(tzinfo=None),
    ))
    return round_row


def _rank_and_queue(
    db: Session,
    dataset: Dataset,
    version: DatasetVersion,
    matched: list[tuple[DatasetSample, dict[str, Any]]],
    review_budget: int | None,
    rank_by: str,
) -> ReviewRound:
    if rank_by not in RANK_FIELDS:
        raise ValueError(f"Unsupported rank_by value: {rank_by}")
    if not matched:
        raise ValueError("No model-evidence rows matched this dataset version.")

    available = [sample for sample, _ in matched]
    if not any(float(getattr(s.evidence, rank_by, 0.0) or 0.0) != 0.0 for s in available):
        raise ValueError(f"No non-zero {rank_by} values were provided for the matched samples.")

    ranked_samples = sorted(
        available,
        key=lambda s: float(getattr(s.evidence, rank_by, 0.0) or 0.0),
        reverse=True,
    )
    budget = review_budget if review_budget and review_budget > 0 else recommended_review_budget(len(ranked_samples))
    selected = ranked_samples[: min(budget, len(ranked_samples))]

    existing_round = db.scalar(
        select(ReviewRound)
        .where(ReviewRound.dataset_version_id == version.id)
        .order_by(ReviewRound.created_at.desc())
    )
    if existing_round and existing_round.status in {"active", "pending"}:
        db.query(ReviewQueueItem).filter(ReviewQueueItem.review_round_id == existing_round.id).delete(synchronize_session=False)
        round_row = existing_round
    else:
        existing_rounds = db.scalars(select(ReviewRound).where(ReviewRound.dataset_version_id == version.id)).all()
        max_round = 0
        for existing in existing_rounds:
            try:
                max_round = max(max_round, int(str(existing.round_number).lstrip("R")))
            except (TypeError, ValueError):
                pass
        round_row = ReviewRound(
            id=f"rr-{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d%H%M%S%f')}",
            dataset_version_id=version.id,
            round_number=f"R{max_round + 1}",
            status="active",
        )
        db.add(round_row)
        db.flush()

    for rank, sample in enumerate(selected, start=1):
        sample.evidence.priority_rank = rank
        sample.evidence.priority = _priority(rank)
        sample.evidence.selection_reason = f"Stage 1 candidate + evidence re-ranking by {rank_by.replace('_', ' ')}"
        sample.review_status = "pending"
        db.add(
            ReviewQueueItem(
                id=f"rq-{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d%H%M%S%f')}-{rank:04d}",
                review_round_id=round_row.id,
                sample_id=sample.id,
                priority=sample.evidence.priority,
                rank=rank,
                queue_status="pending",
                priority_reason=sample.evidence.selection_reason,
            )
        )

    round_row.selected_count = len(selected)
    round_row.candidate_pool_count = len(available)
    round_row.reviewed_count = 0
    round_row.corrected_count = 0
    round_row.kept_count = 0
    round_row.disagreed_count = 0
    round_row.status = "active"

    db.add(
        ProcessingJob(
            id=f"job-{datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y%m%d%H%M%S%f')}",
            dataset_id=dataset.id,
            job_type="candidate_scoring",
            status="completed",
            progress=100,
            started_at=datetime.now(timezone.utc).replace(tzinfo=None),
            completed_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
    )
    return round_row


async def _read_and_merge_artifacts(files: list[UploadFile]) -> tuple[list[dict[str, Any]], list[str]]:
    merged: dict[str, dict[str, Any]] = {}
    sources: list[str] = []
    for upload in files:
        filename = upload.filename or "evidence.csv"
        content = await upload.read()
        if not content:
            raise ValueError(f"Evidence file is empty: {filename}")
        ext = Path(filename).suffix.lower()
        if ext == ".npz":
            records, phase = _records_from_npz(content, filename)
            sources.append(phase)
        else:
            records = _records_from_upload(content, filename)
            sources.append(filename)
        for row in records:
            sid = str(row.get("sample_id") or row.get("id") or row.get("original_sample_id") or "").strip()
            if not sid:
                raise ValueError(f"Evidence file {filename} contains a row without sample_id.")
            merged.setdefault(sid, {"sample_id": sid}).update(row)
    return list(merged.values()), sources


@router.post("/import")
async def import_model_evidence(
    dataset_id: str = Form(...),
    file: UploadFile = File(...),
    review_budget: int | None = Form(None),
    rank_by: str = Form("suspicion_score"),
    db: Session = Depends(get_db),
):
    return await _import_common(dataset_id, [file], review_budget, rank_by, db)


@router.post("/import-artifacts")
async def import_model_artifacts(
    dataset_id: str = Form(...),
    files: list[UploadFile] = File(...),
    review_budget: int | None = Form(None),
    rank_by: str = Form("suspicion_score"),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(400, "Choose at least one CSV, JSON, or NPZ model artifact.")
    return await _import_common(dataset_id, files, review_budget, rank_by, db)


@router.post("/import-adaptive")
async def import_adaptive_artifacts(
    dataset_id: str = Form(...),
    files: list[UploadFile] = File(...),
    review_budget: int | None = Form(None),
    candidate_pool_size: int | None = Form(None),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(400, "Choose one or more CSV, JSON, or NPZ model artifacts.")
    dataset = db.get(Dataset, dataset_id)
    if not dataset or not dataset.versions:
        raise HTTPException(404, "Dataset not found")
    version = dataset.versions[-1]
    try:
        records, sources = await _read_and_merge_artifacts(files)
        matched = _match_records(version, records)
        _apply_records_to_samples(matched, db)
        db.flush()
        round_row = _adaptive_select(db, dataset, version, matched, review_budget, candidate_pool_size)
        db.commit()
        requested_budget = review_budget if review_budget and review_budget > 0 else recommended_review_budget(len(matched))
        requested_pool = candidate_pool_size if candidate_pool_size and candidate_pool_size > 0 else recommended_candidate_pool_size(len(matched), requested_budget)
        actual_pool = min(requested_pool, len(matched))
        return {
            "datasetId": dataset.id,
            "datasetVersion": version.version_number,
            "evidenceImported": len(matched),
            "candidatePool": actual_pool,
            "selected": round_row.selected_count,
            "reviewRound": round_row.round_number,
            "reviewRoundId": round_row.id,
            "sources": sources,
            "status": "complete",
            "message": "Colab evidence imported and adaptive review queue created.",
        }
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc


async def _import_common(
    dataset_id: str,
    files: list[UploadFile],
    review_budget: int | None,
    rank_by: str,
    db: Session,
):
    if rank_by not in RANK_FIELDS:
        raise HTTPException(400, "Unsupported rank_by value.")

    dataset = db.get(Dataset, dataset_id)
    if not dataset or not dataset.versions:
        raise HTTPException(404, "Dataset not found")
    version = dataset.versions[-1]

    try:
        records, sources = await _read_and_merge_artifacts(files)
        if not records:
            raise ValueError("Evidence upload is empty.")
        matched = _match_records(version, records)
        if not any(any(str(row.get(k, "")).strip() for k in EVIDENCE_FIELDS) for _, row in matched):
            raise ValueError("Evidence must contain at least one supported evidence metric.")

        _apply_records_to_samples(matched, db)
        db.flush()
        round_row = _rank_and_queue(db, dataset, version, matched, review_budget, rank_by)
        db.commit()

        return {
            "datasetId": dataset.id,
            "datasetVersion": version.version_number,
            "evidenceImported": len(matched),
            "reviewBudget": review_budget if review_budget and review_budget > 0 else recommended_review_budget(len(matched)),
            "selected": round_row.selected_count,
            "rankBy": rank_by,
            "reviewRound": round_row.round_number,
            "reviewRoundId": round_row.id,
            "sources": sources,
            "status": "complete",
            "message": "Model evidence imported and review queue created.",
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
