from datetime import datetime, timezone
from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    dataset_type: Mapped[str] = mapped_column(String(80), default="image")
    active_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    versions: Mapped[list["DatasetVersion"]] = relationship(back_populates="dataset", cascade="all, delete-orphan")


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"), nullable=False, index=True)
    version_number: Mapped[str] = mapped_column(String(32), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    class_count: Mapped[int] = mapped_column(Integer, default=0)
    noise_rate: Mapped[float] = mapped_column(Float, default=0.0)
    noise_source: Mapped[str] = mapped_column(String(40), default="not_available", nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), default="system")
    parent_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    dataset: Mapped[Dataset] = relationship(back_populates="versions")
    samples: Mapped[list["DatasetSample"]] = relationship(back_populates="dataset_version", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("dataset_id", "version_number", name="uq_dataset_version"),)


class DatasetSample(Base):
    __tablename__ = "dataset_samples"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id"), nullable=False, index=True)
    original_sample_id: Mapped[str] = mapped_column(String(100), nullable=False)
    storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    original_label: Mapped[str] = mapped_column(String(100), nullable=False)
    current_label: Mapped[str] = mapped_column(String(100), nullable=False)
    dataset_split: Mapped[str] = mapped_column(String(30), default="unspecified", index=True)
    predicted_label: Mapped[str] = mapped_column(String(100), default="unknown")
    subgroup: Mapped[str] = mapped_column(String(100), default="unknown")
    review_status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    dataset_version: Mapped[DatasetVersion] = relationship(back_populates="samples")
    evidence: Mapped["SampleEvidence | None"] = relationship(back_populates="sample", uselist=False, cascade="all, delete-orphan")


class SampleEvidence(Base):
    __tablename__ = "sample_evidence"
    sample_id: Mapped[str] = mapped_column(ForeignKey("dataset_samples.id"), primary_key=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    loss: Mapped[float] = mapped_column(Float, default=0.0)
    uncertainty: Mapped[float] = mapped_column(Float, default=0.0)
    suspicion_score: Mapped[float] = mapped_column(Float, default=0.0)
    influence_score: Mapped[float] = mapped_column(Float, default=0.0)
    diversity_score: Mapped[float] = mapped_column(Float, default=0.0)
    priority: Mapped[str] = mapped_column(String(30), default="medium")
    priority_rank: Mapped[int] = mapped_column(Integer, default=0)
    selection_reason: Mapped[str] = mapped_column(Text, default="")
    prediction_source: Mapped[str] = mapped_column(String(30), default="training_set")
    oof_fold: Mapped[int | None] = mapped_column(Integer, nullable=True)
    top_margin: Mapped[float] = mapped_column(Float, default=0.0)
    neighbor_support: Mapped[float] = mapped_column(Float, default=0.0)
    decision_band: Mapped[str] = mapped_column(String(40), default="review")
    sample: Mapped[DatasetSample] = relationship(back_populates="evidence")


class ReviewRound(Base):
    __tablename__ = "review_rounds"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id"), nullable=False, index=True)
    round_number: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="active")
    selected_count: Mapped[int] = mapped_column(Integer, default=0)
    candidate_pool_count: Mapped[int] = mapped_column(Integer, default=0)
    reviewed_count: Mapped[int] = mapped_column(Integer, default=0)
    corrected_count: Mapped[int] = mapped_column(Integer, default=0)
    kept_count: Mapped[int] = mapped_column(Integer, default=0)
    disagreed_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ReviewQueueItem(Base):
    __tablename__ = "review_queue"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    review_round_id: Mapped[str] = mapped_column(ForeignKey("review_rounds.id"), nullable=False, index=True)
    sample_id: Mapped[str] = mapped_column(ForeignKey("dataset_samples.id"), nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(30), default="medium")
    rank: Mapped[int] = mapped_column(Integer, default=0)
    queue_status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    priority_reason: Mapped[str] = mapped_column(Text, default="")


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sample_id: Mapped[str] = mapped_column(ForeignKey("dataset_samples.id"), nullable=False, index=True)
    reviewer: Mapped[str] = mapped_column(String(120), default="Demo Reviewer")
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    old_label: Mapped[str] = mapped_column(String(100), nullable=False)
    new_label: Mapped[str] = mapped_column(String(100), nullable=False)
    round: Mapped[str] = mapped_column(String(32), default="R1")
    comment: Mapped[str] = mapped_column(Text, default="")
    reviewed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LabelProvenance(Base):
    __tablename__ = "label_provenance"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sample_id: Mapped[str] = mapped_column(ForeignKey("dataset_samples.id"), nullable=False, index=True)
    original_label: Mapped[str] = mapped_column(String(100), nullable=False)
    old_label: Mapped[str] = mapped_column(String(100), nullable=False)
    new_label: Mapped[str] = mapped_column(String(100), nullable=False)
    reviewer: Mapped[str] = mapped_column(String(120), default="system")
    decision: Mapped[str] = mapped_column(String(20), default="CORRECT")
    reason: Mapped[str] = mapped_column(Text, default="")
    round: Mapped[str] = mapped_column(String(32), default="R1")
    dataset_version: Mapped[str] = mapped_column(String(32), default="v1")
    model_version: Mapped[str] = mapped_column(String(64), default="Not retrained")
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ModelRun(Base):
    __tablename__ = "model_runs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    dataset_version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id"), nullable=False, index=True)
    parent_model_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="completed")
    epochs: Mapped[int] = mapped_column(Integer, default=0)
    batch_size: Mapped[int] = mapped_column(Integer, default=0)
    learning_rate: Mapped[float] = mapped_column(Float, default=0.0)
    training_time: Mapped[float] = mapped_column(Float, default=0.0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    model_path: Mapped[str | None] = mapped_column(String(500), nullable=True)


class ModelClassCatalog(Base):
    __tablename__ = "model_class_catalog"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_run_id: Mapped[str] = mapped_column(ForeignKey("model_runs.id"), nullable=False, index=True)
    class_id: Mapped[int] = mapped_column(Integer, nullable=False)
    class_name: Mapped[str] = mapped_column(String(100), nullable=False)
    source: Mapped[str] = mapped_column(String(40), default="dataset")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("model_run_id", "class_id", name="uq_model_class_catalog_id"),)


class DatasetClassCatalog(Base):
    __tablename__ = "dataset_class_catalog"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id"), nullable=False, index=True)
    class_name: Mapped[str] = mapped_column(String(100), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    match_class_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    match_type: Mapped[str] = mapped_column(String(40), default="new")
    mapping_status: Mapped[str] = mapped_column(String(30), default="unresolved")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("dataset_version_id", "class_name", name="uq_dataset_class_catalog_class"),)


class ClassMapping(Base):
    __tablename__ = "class_mappings"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id"), nullable=False, index=True)
    source_class_name: Mapped[str] = mapped_column(String(100), nullable=False)
    target_class_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    mapping_type: Mapped[str] = mapped_column(String(40), default="semantic_candidate")
    status: Mapped[str] = mapped_column(String(30), default="pending")
    confirmed_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("dataset_version_id", "source_class_name", name="uq_class_mapping_source"),)


class AutomaticCorrection(Base):
    __tablename__ = "automatic_corrections"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sample_id: Mapped[str] = mapped_column(ForeignKey("dataset_samples.id"), nullable=False, index=True)
    dataset_version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id"), nullable=False, index=True)
    model_run_id: Mapped[str] = mapped_column(ForeignKey("model_runs.id"), nullable=False, index=True)
    old_label: Mapped[str] = mapped_column(String(100), nullable=False)
    proposed_label: Mapped[str] = mapped_column(String(100), nullable=False)
    final_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="proposed")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    suspicion_score: Mapped[float] = mapped_column(Float, default=0.0)
    neighbor_support: Mapped[float] = mapped_column(Float, default=0.0)
    recheck_prediction: Mapped[str | None] = mapped_column(String(100), nullable=True)
    recheck_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ModelMetric(Base):
    __tablename__ = "model_metrics"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_run_id: Mapped[str] = mapped_column(ForeignKey("model_runs.id"), nullable=False, index=True)
    accuracy: Mapped[float] = mapped_column(Float, default=0.0)
    macro_f1: Mapped[float] = mapped_column(Float, default=0.0)
    precision: Mapped[float] = mapped_column(Float, default=0.0)
    recall: Mapped[float] = mapped_column(Float, default=0.0)
    class_gap: Mapped[float] = mapped_column(Float, default=0.0)
    review_effort: Mapped[int] = mapped_column(Integer, default=0)
    compute_time: Mapped[float] = mapped_column(Float, default=0.0)
    confusion_matrix: Mapped[str] = mapped_column(Text, default="[]")


class ClassMetric(Base):
    __tablename__ = "class_metrics"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_run_id: Mapped[str] = mapped_column(ForeignKey("model_runs.id"), nullable=False, index=True)
    class_id: Mapped[int] = mapped_column(Integer, nullable=False)
    class_name: Mapped[str] = mapped_column(String(100), nullable=False)
    accuracy: Mapped[float] = mapped_column(Float, default=0.0)
    precision: Mapped[float] = mapped_column(Float, default=0.0)
    recall: Mapped[float] = mapped_column(Float, default=0.0)
    f1: Mapped[float] = mapped_column(Float, default=0.0)


class ExperimentRun(Base):
    __tablename__ = "experiment_runs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    method: Mapped[str] = mapped_column(String(80), nullable=False)
    k: Mapped[int] = mapped_column(Integer, default=0)
    dataset_version_id: Mapped[str] = mapped_column(ForeignKey("dataset_versions.id"), nullable=False)
    review_round: Mapped[str] = mapped_column(String(32), default="R1")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ExperimentResult(Base):
    __tablename__ = "experiment_results"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    experiment_run_id: Mapped[str] = mapped_column(ForeignKey("experiment_runs.id"), nullable=False, index=True)
    precision_at_k: Mapped[float] = mapped_column(Float, default=0.0)
    recall_at_k: Mapped[float] = mapped_column(Float, default=0.0)
    noisy_found: Mapped[int] = mapped_column(Integer, default=0)
    accuracy: Mapped[float] = mapped_column(Float, default=0.0)
    macro_f1: Mapped[float] = mapped_column(Float, default=0.0)
    class_gap: Mapped[float] = mapped_column(Float, default=0.0)
    review_effort: Mapped[int] = mapped_column(Integer, default=0)
    compute_time: Mapped[float] = mapped_column(Float, default=0.0)


class AdaptiveSelection(Base):
    __tablename__ = "adaptive_selection"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    review_round_id: Mapped[str] = mapped_column(ForeignKey("review_rounds.id"), nullable=False, index=True)
    sample_id: Mapped[str] = mapped_column(ForeignKey("dataset_samples.id"), nullable=False, index=True)
    selection_rank: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    selection_reason: Mapped[str] = mapped_column(Text, default="")
    influence_component: Mapped[float] = mapped_column(Float, default=0.0)
    diversity_component: Mapped[float] = mapped_column(Float, default=0.0)
    subgroup_component: Mapped[float] = mapped_column(Float, default=0.0)
    feedback_component: Mapped[float] = mapped_column(Float, default=0.0)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"), nullable=False, index=True)
    job_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="")


class UploadJob(Base):
    __tablename__ = "upload_jobs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.id"), nullable=True, index=True)
    total_files: Mapped[int] = mapped_column(Integer, default=0)
    total_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    result_json: Mapped[str] = mapped_column(Text, default="")
    manifest_path: Mapped[str] = mapped_column(String(500), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
