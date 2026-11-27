from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DatasetCreate(BaseModel):
    name: str
    description: str = ""
    dataset_type: str = "image"
    samples: int = 0
    classes: int = 0
    noise_rate: float = Field(0.0, ge=0.0, le=1.0)


class DatasetOut(ORMModel):
    id: str
    name: str
    description: str
    dataset_type: str
    active_version_id: str | None
    created_at: datetime
    updated_at: datetime
    version: str | None = None
    samples: int = 0
    classes: int = 0
    noiseRate: float = 0.0
    status: str = "ready"
    model: str = "Pending"
    created: str | None = None


class EvidenceOut(ORMModel):
    confidence: float
    loss: float
    uncertainty: float
    suspicion_score: float
    influence_score: float
    diversity_score: float
    priority: str
    priority_rank: int
    selection_reason: str


class SampleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    original_sample_id: str
    storage_path: str | None
    original_label: str
    current_label: str
    predicted_label: str
    subgroup: str
    review_status: str
    confidence: float = 0.0
    loss: float = 0.0
    uncertainty: float = 0.0
    suspicion_score: float = 0.0
    influence_score: float = 0.0
    diversity_score: float = 0.0
    priority: str = "medium"
    rank: int = 0
    selection_reason: str = ""


class ReviewCreate(BaseModel):
    sampleId: str
    decision: Literal["KEEP", "CORRECT", "DISAGREE"]
    oldLabel: str | None = None
    newLabel: str | None = None
    reviewer: str = "Demo Reviewer"
    round: str = "R1"
    comment: str = ""


class HumanLabelReviewCreate(BaseModel):
    sampleId: str
    humanLabel: str
    reviewer: str = "Demo Reviewer"
    round: str = "R1"
    comment: str = ""


class DisagreeReviewCreate(BaseModel):
    sampleId: str
    reason: str
    reviewer: str = "Demo Reviewer"
    round: str = "R1"
    comment: str = ""


class ReviewOut(BaseModel):
    id: str
    sampleId: str
    reviewer: str
    decision: str
    oldLabel: str
    newLabel: str
    round: str
    timestamp: str
    comment: str


class ProvenanceOut(BaseModel):
    id: str
    sampleId: str
    originalLabel: str
    oldLabel: str
    newLabel: str
    reviewer: str
    decision: str = "CORRECT"
    reason: str = ""
    round: str
    datasetVersion: str
    modelVersion: str
    timestamp: str


class ModelOut(BaseModel):
    id: str
    version: str
    datasetVersion: str
    parentModel: str | None
    status: str
    epochs: int
    batchSize: int
    learningRate: float
    trainingTime: float
    started: str | None
    completed: str | None
    accuracy: float
    macroF1: float
    classGap: float


class MessageOut(BaseModel):
    message: str
    data: Any | None = None
