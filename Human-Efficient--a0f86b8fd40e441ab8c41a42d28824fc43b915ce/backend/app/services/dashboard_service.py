from collections import Counter
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.models import Dataset, DatasetSample, DatasetVersion, ModelMetric, ModelRun, Review, ReviewQueueItem, ReviewRound
from app.services.serializers import model_to_dict, review_to_dict


def _latest_version(db: Session, dataset_id: str):
    return db.scalar(
        select(DatasetVersion)
        .where(DatasetVersion.dataset_id == dataset_id)
        .order_by(DatasetVersion.created_at.desc())
        .limit(1)
    )


def dashboard(db: Session) -> dict:
    """Return dashboard data using aggregate queries instead of loading an entire dataset.

    Large uploaded image datasets can contain tens/hundreds of thousands of samples.
    The dashboard must remain responsive and must not materialize every sample/evidence
    row just to calculate counts and charts.
    """
    datasets = db.scalars(select(Dataset).order_by(Dataset.created_at.desc())).all()
    active_dataset = next((d for d in datasets if d.id != "ds-cifar10"), datasets[0] if datasets else None)
    active_version = _latest_version(db, active_dataset.id) if active_dataset else None

    active_version_id = active_version.id if active_version else None

    total_samples = int(active_version.sample_count or 0) if active_version else 0
    loaded_sample_count = int(
        db.scalar(
            select(func.count(DatasetSample.id)).where(DatasetSample.dataset_version_id == active_version_id)
        ) or 0
    ) if active_version_id else 0

    # All dashboard sample metrics are computed in SQL. This avoids materializing
    # hundreds of thousands of ORM objects and triggering N+1 evidence queries.
    suspicious = int(
        db.scalar(
            select(func.count(DatasetSample.id))
            .join(DatasetSample.evidence)
            .where(
                DatasetSample.dataset_version_id == active_version_id,
                # SampleEvidence is joined through the relationship; use the mapped
                # column via the relationship join and compare the generated column.
            )
        ) or 0
    ) if False else 0

    if active_version_id:
        from app.models import SampleEvidence
        suspicious = int(
            db.scalar(
                select(func.count(DatasetSample.id))
                .join(SampleEvidence, SampleEvidence.sample_id == DatasetSample.id)
                .where(
                    DatasetSample.dataset_version_id == active_version_id,
                    SampleEvidence.suspicion_score >= 0.5,
                )
            ) or 0
        )

    reviews_query = (
        select(Review)
        .join(DatasetSample, DatasetSample.id == Review.sample_id)
        .where(DatasetSample.dataset_version_id == active_version_id)
        .order_by(Review.reviewed_at.desc())
    ) if active_version_id else select(Review).where(False)
    recent_reviews = list(db.scalars(reviews_query.limit(10)).all())

    review_outcome_rows = (
        db.execute(
            select(Review.decision, func.count(Review.id))
            .join(DatasetSample, DatasetSample.id == Review.sample_id)
            .where(DatasetSample.dataset_version_id == active_version_id)
            .group_by(Review.decision)
        ).all()
        if active_version_id else []
    )
    review_outcomes = Counter({decision: int(count) for decision, count in review_outcome_rows})
    corrected = review_outcomes.get("CORRECT", 0)
    reviewed = sum(review_outcomes.values())

    active_rounds = (
        db.scalars(
            select(ReviewRound)
            .where(ReviewRound.dataset_version_id == active_version_id)
            .order_by(ReviewRound.created_at.asc())
        ).all()
        if active_version_id else []
    )

    pending = 0
    if active_rounds:
        round_ids = [r.id for r in active_rounds]
        pending = int(
            db.scalar(
                select(func.count(ReviewQueueItem.id)).where(
                    ReviewQueueItem.review_round_id.in_(round_ids),
                    ReviewQueueItem.queue_status == "pending",
                )
            ) or 0
        )

    class_distribution_rows = (
        db.execute(
            select(DatasetSample.subgroup, func.count(DatasetSample.id))
            .where(
                DatasetSample.dataset_version_id == active_version_id,
                DatasetSample.subgroup.is_not(None),
                DatasetSample.subgroup != "",
            )
            .group_by(DatasetSample.subgroup)
            .order_by(func.count(DatasetSample.id).desc())
        ).all()
        if active_version_id else []
    )
    class_distribution = Counter({name: int(count) for name, count in class_distribution_rows})

    models = (
        db.scalars(
            select(ModelRun)
            .where(ModelRun.dataset_version_id == active_version_id)
            .order_by(ModelRun.completed_at.desc().nullslast())
        ).all()
        if active_version_id else []
    )
    latest_model = models[0] if models else None
    latest_metric = (
        db.scalar(select(ModelMetric).where(ModelMetric.model_run_id == latest_model.id))
        if latest_model else None
    )

    recent_models = []
    for m in models[:5]:
        recent_models.append(
            model_to_dict(
                m,
                db.scalar(select(ModelMetric).where(ModelMetric.model_run_id == m.id)),
                active_version.version_number if active_version else "v1",
            )
        )

    model_performance = []
    for m in models:
        if m.status != "completed":
            continue
        metric = db.scalar(select(ModelMetric).where(ModelMetric.model_run_id == m.id))
        model_performance.append({
            "version": m.version,
            "accuracy": metric.accuracy if metric else 0,
            "macroF1": metric.macro_f1 if metric else 0,
        })
        if len(model_performance) >= 5:
            break

    recent_datasets = []
    for d in datasets[:5]:
        version = _latest_version(db, d.id)
        recent_datasets.append({
            "id": d.id,
            "name": d.name,
            "version": version.version_number if version else "v1",
            "samples": int(version.sample_count or 0) if version else 0,
            "noiseRate": (version.noise_rate * 100.0) if version else 0,
            "status": "ready",
            "created": d.created_at.date().isoformat(),
        })

    active_round = active_rounds[-1] if active_rounds else None

    return {
        "totalDatasets": len(datasets),
        "activeDatasetId": active_dataset.id if active_dataset else None,
        "activeDataset": active_dataset.name if active_dataset else None,
        "totalSamples": total_samples,
        "loadedSampleCount": loaded_sample_count,
        "noiseRate": ((active_version.noise_rate * 100.0) if active_version else 0.0),
        "suspiciousSamples": suspicious,
        "pendingReviews": pending,
        "samplesReviewed": reviewed,
        "samplesCorrected": corrected,
        "correctionYield": round((corrected / reviewed * 100) if reviewed else 0.0, 2),
        "currentDatasetVersion": active_version.version_number if active_version else "v1",
        "currentModelVersion": (latest_model.version if latest_model and latest_model.status == "completed" else "Not trained"),
        "accuracy": latest_metric.accuracy if latest_metric else 0.0,
        "macroF1": latest_metric.macro_f1 if latest_metric else 0.0,
        "classGap": latest_metric.class_gap if latest_metric else 0.0,
        "reviewOutcomes": [{"name": k, "value": v} for k, v in review_outcomes.items()],
        "classDistribution": [{"name": k, "value": v} for k, v in class_distribution.items()],
        "roundProgress": [
            {"round": r.round_number, "selected": r.selected_count, "reviewed": r.reviewed_count, "corrected": r.corrected_count}
            for r in active_rounds
        ],
        "currentReviewRound": active_round.round_number if active_round else None,
        "modelPerformance": model_performance,
        "recentDatasets": recent_datasets,
        "recentModels": recent_models,
        "recentReviews": [review_to_dict(r) for r in recent_reviews],
    }
