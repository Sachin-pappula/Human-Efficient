from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.compatibility_service import analyse_dataset_compatibility, confirm_mapping

router = APIRouter(prefix="/compatibility", tags=["compatibility"])


class MappingRequest(BaseModel):
    datasetVersionId: str
    sourceClass: str
    targetClass: str | None = None
    action: str
    reviewer: str = "Demo Reviewer"


@router.get("/{dataset_id}")
def get_compatibility(dataset_id: str, model_id: str | None = None, db: Session = Depends(get_db)):
    try:
        return analyse_dataset_compatibility(db, dataset_id, model_id)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/mappings")
def save_mapping(payload: MappingRequest, db: Session = Depends(get_db)):
    try:
        return confirm_mapping(db, payload.datasetVersionId, payload.sourceClass, payload.targetClass, payload.action, payload.reviewer)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
