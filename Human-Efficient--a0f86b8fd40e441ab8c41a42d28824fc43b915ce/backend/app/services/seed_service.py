from datetime import datetime, timezone, timedelta
import json
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import *
from app.db.session import Base

LABELS = ["airplane", "automobile", "bird", "cat", "deer", "dog", "frog", "horse", "ship", "truck"]


def seed_demo(db: Session) -> None:
    if db.scalar(select(Dataset.id).limit(1)):
        return
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    ds = Dataset(id="ds-cifar10", name="CIFAR-10 Noisy Training Set", description="Controlled noisy-label research dataset.", dataset_type="image", created_at=now - timedelta(days=7))
    dv = DatasetVersion(id="dv-cifar10-v1", dataset_id=ds.id, version_number="v1", sample_count=50000, class_count=10, noise_rate=0.20, noise_source="controlled_research", created_by="seed", created_at=now - timedelta(days=7))
    ds.active_version_id = dv.id
    ds.versions.append(dv)
    db.add(ds)
    db.flush()  # Persist Dataset/Version before dependent rows are seeded.
    round1 = ReviewRound(id="rr-r1", dataset_version_id=dv.id, round_number="R1", status="completed", selected_count=5000, candidate_pool_count=10000, reviewed_count=5000, corrected_count=4229, kept_count=771, disagreed_count=0, created_at=now - timedelta(days=5))
    db.add(round1)
    db.flush()  # ReviewQueueItem/AdaptiveSelection reference this round via FK.
    classes = LABELS
    for i in range(1, 101):
        sid = f"S-{i:05d}"
        label = classes[(i - 1) % 10]
        pred = classes[(i + 1) % 10] if i % 7 == 0 else label
        sample = DatasetSample(id=sid, dataset_version_id=dv.id, original_sample_id=str(i - 1), storage_path=None, original_label=label, current_label=label, dataset_split="unspecified", predicted_label=pred, subgroup=label, review_status="pending")
        db.add(sample)
        e = SampleEvidence(sample_id=sid, confidence=max(0.05, 0.99 - (i % 20) * 0.04), loss=0.15 + (i % 20) * 0.12, uncertainty=min(0.99, 0.03 + (i % 15) * 0.055), suspicion_score=min(0.99, 0.30 + (i % 17) * 0.04), influence_score=min(0.99, 0.15 + (i % 11) * 0.07), diversity_score=min(0.99, 0.20 + (i % 13) * 0.06), priority="high" if i <= 25 else "medium", priority_rank=i, selection_reason="High loss + confidence disagreement" if i % 7 == 0 else "Candidate selected from ranked evidence")
        db.add(e)
    db.flush()  # Ensure all sample/evidence parent rows exist before queue items.
    for i in range(1, 26):
        sid = f"S-{i:05d}"
        e = db.get(SampleEvidence, sid)
        db.add(ReviewQueueItem(id=f"rq-{i:04d}", review_round_id=round1.id, sample_id=sid, priority=e.priority, rank=i, queue_status="pending", priority_reason=e.selection_reason))
    db.flush()
    model_v1 = ModelRun(id="model-v1", version="ResNet-18 V1", dataset_version_id=dv.id, parent_model_id=None, status="completed", epochs=10, batch_size=128, learning_rate=0.001, training_time=223.0, started_at=now - timedelta(days=6), completed_at=now - timedelta(days=6, minutes=-4), model_path="artifacts/resnet18_baseline_noisy.pt")
    db.add(model_v1)
    db.flush()
    metric_v1 = ModelMetric(id="metric-v1", model_run_id=model_v1.id, accuracy=0.7294, macro_f1=0.7318, precision=0.7300, recall=0.7294, class_gap=0.354, review_effort=0, compute_time=223.0, confusion_matrix=json.dumps([[8,1,0,0,0,0,0,0,0,1] for _ in range(10)]))
    db.add(metric_v1)
    for idx, name in enumerate(classes):
        acc = [0.70,0.74,0.76,0.66,0.73,0.71,0.75,0.72,0.79,0.72][idx]
        db.add(ClassMetric(id=f"cm-v1-{idx}", model_run_id=model_v1.id, class_id=idx, class_name=name, accuracy=acc, precision=acc, recall=acc, f1=acc))
    db.flush()
    model_v2 = ModelRun(id="model-v2-demo", version="ResNet-18 V2 (demo)", dataset_version_id=dv.id, parent_model_id=model_v1.id, status="not_trained", epochs=10, batch_size=128, learning_rate=0.001, training_time=0.0)
    db.add(model_v2)
    db.flush()
    metric_v2 = ModelMetric(id="metric-v2-demo", model_run_id=model_v2.id, accuracy=0.0000, macro_f1=0.0000, precision=0.0, recall=0.0, class_gap=0.0, review_effort=5000, compute_time=0.0)
    db.add(metric_v2)
    methods = [
        ("EXP-RANDOM", "Random", 5000, 0.2026, 0.1013, 1013, 0.7294, 0.7318, 0.354, 5000, 221.0),
        ("EXP-UNC", "Uncertainty", 5000, 0.2828, 0.1414, 1414, 0.0, 0.0, 0.0, 5000, 222.0),
        ("EXP-LOSS", "Loss", 5000, 0.9542, 0.4771, 4771, 0.0, 0.0, 0.0, 5000, 223.0),
        ("EXP-CONF", "Confidence", 5000, 0.9542, 0.4771, 4771, 0.0, 0.0, 0.0, 5000, 223.0),
        ("EXP-SUSP", "Suspicion", 5000, 0.7904, 0.3952, 3952, 0.0, 0.0, 0.0, 5000, 230.0),
        ("EXP-INF", "Influence", 5000, 0.7616, 0.3807, 3808, 0.0, 0.0, 0.0, 5000, 250.0),
        ("EXP-DIV", "Diversity", 5000, 0.2086, 0.1043, 1043, 0.0, 0.0, 0.0, 5000, 16.9),
        ("EXP-ADAPT", "Adaptive", 5000, 0.8458, 0.4229, 4229, 0.7607, 0.7628, 0.275, 5000, 666.0),
    ]
    for eid, method, k, p, r, noisy_found, acc, f1, gap, effort, ct in methods:
        er = ExperimentRun(id=eid, name=f"{method} K=5000", method=method, k=k, dataset_version_id=dv.id, review_round="R1", started_at=now - timedelta(days=4), completed_at=now - timedelta(days=4, minutes=-1))
        db.add(er)
    db.flush()  # Persist ExperimentRun parents before inserting ExperimentResult rows.
    for eid, method, k, p, r, noisy_found, acc, f1, gap, effort, ct in methods:
        db.add(ExperimentResult(id=f"RES-{eid}", experiment_run_id=eid, precision_at_k=p, recall_at_k=r, noisy_found=noisy_found, accuracy=acc, macro_f1=f1, class_gap=gap, review_effort=effort, compute_time=ct))
    db.flush()
    for i in range(1, 16):
        sid = f"S-{i:05d}"
        db.add(AdaptiveSelection(id=f"AS-{i:04d}", review_round_id=round1.id, sample_id=sid, selection_rank=i, score=0.95 - i * 0.01, selection_reason="Stage 1 candidate + Stage 2 re-ranking", influence_component=0.2, diversity_component=0.2, subgroup_component=0.2, feedback_component=0.35))
    db.commit()


def reconcile_review_queue_state(db: Session) -> None:
    """Repair legacy completed rounds that still own pending HITL queue items.

    This mirrors migration 0005 but also runs at application startup, because a
    fresh database is seeded after migrations have already completed. That keeps
    the demo/research seed from leaving a completed round with pending work.
    """
    from datetime import datetime, timezone
    from sqlalchemy import select

    completed = db.scalars(
        select(ReviewRound).where(ReviewRound.status == "completed").order_by(ReviewRound.created_at.asc())
    ).all()
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    for old_round in completed:
        pending_items = db.scalars(
            select(ReviewQueueItem)
            .where(ReviewQueueItem.review_round_id == old_round.id)
            .where(ReviewQueueItem.queue_status == "pending")
            .order_by(ReviewQueueItem.rank.asc(), ReviewQueueItem.id.asc())
        ).all()
        if not pending_items:
            continue

        active_round = db.scalar(
            select(ReviewRound)
            .where(ReviewRound.dataset_version_id == old_round.dataset_version_id)
            .where(ReviewRound.status.in_(["active", "pending"]))
            .order_by(ReviewRound.created_at.desc())
        )
        if active_round:
            for item in pending_items:
                item.review_round_id = active_round.id
            continue

        hitl_id = f"{old_round.id}-hitl"
        hitl = db.get(ReviewRound, hitl_id)
        if hitl is None:
            hitl = ReviewRound(
                id=hitl_id,
                dataset_version_id=old_round.dataset_version_id,
                round_number=f"{old_round.round_number}-HITL",
                status="active",
                selected_count=len(pending_items),
                candidate_pool_count=old_round.candidate_pool_count or len(pending_items),
                reviewed_count=0,
                corrected_count=0,
                kept_count=0,
                disagreed_count=0,
                created_at=now,
            )
            db.add(hitl)
            db.flush()
        for item in pending_items:
            item.review_round_id = hitl.id

    db.commit()


def reconcile_human_review_routing(db: Session) -> None:
    """Synchronize review routing from the authoritative decision band.

    V31 uses explicit decision bands: only ``human_review`` enters the actual
    human queue. Older runs can contain stale ``review_status`` values (for
    example ``pending`` on a sample that is now only ``monitor``). Repair both
    queued items and sample-level status at startup without deleting evidence
    or provenance.
    """
    final_human_statuses = {"corrected", "kept", "disagreed"}

    # First reconcile every sample, even samples that no longer have a queue
    # item. This is the key repair for legacy monitor/safe rows that were left
    # as ``pending`` after earlier model runs.
    all_samples = db.scalars(select(DatasetSample)).all()
    for sample in all_samples:
        evidence = db.get(SampleEvidence, sample.id)
        band = evidence.decision_band if evidence else "unscored"
        if band == "safe":
            sample.review_status = "not_required"
        elif band == "monitor":
            sample.review_status = "monitor"
        elif band == "auto_corrected":
            sample.review_status = "auto_corrected"
        elif band == "auto_correct_candidate":
            if sample.review_status not in final_human_statuses:
                sample.review_status = "auto_pending"
        elif band == "human_review":
            # Keep completed human decisions intact. Active HITL routing is
            # enforced below from the actual queue item.
            if sample.review_status not in final_human_statuses and sample.review_status not in {"pending", "not_selected"}:
                sample.review_status = "not_selected"
        elif sample.review_status == "pending":
            sample.review_status = "not_required"

    # Then reconcile all pending queue items. Only explicit HUMAN_REVIEW items
    # are allowed to remain pending.
    queue_items = db.scalars(
        select(ReviewQueueItem).where(ReviewQueueItem.queue_status == "pending")
    ).all()
    for item in queue_items:
        sample = db.get(DatasetSample, item.sample_id)
        if sample is None:
            item.queue_status = "excluded"
            continue
        evidence = db.get(SampleEvidence, sample.id)
        band = evidence.decision_band if evidence else "unscored"
        if band == "human_review":
            if sample.review_status not in final_human_statuses:
                sample.review_status = "pending"
            continue

        item.queue_status = "excluded"

    rounds = db.scalars(select(ReviewRound)).all()
    for round_row in rounds:
        items = db.scalars(
            select(ReviewQueueItem).where(ReviewQueueItem.review_round_id == round_row.id)
        ).all()
        active_items = [
            item for item in items if item.queue_status in {"pending", "corrected", "kept", "disagreed"}
        ]
        round_row.selected_count = len(active_items)
        round_row.reviewed_count = sum(1 for item in active_items if item.queue_status in {"corrected", "kept", "disagreed"})
        round_row.corrected_count = sum(1 for item in active_items if item.queue_status == "corrected")
        round_row.kept_count = sum(1 for item in active_items if item.queue_status == "kept")
        round_row.disagreed_count = sum(1 for item in active_items if item.queue_status == "disagreed")
        if round_row.selected_count == 0:
            round_row.status = "completed"
        elif round_row.reviewed_count >= round_row.selected_count:
            round_row.status = "completed"
        elif round_row.status == "completed":
            round_row.status = "active"

    db.commit()
