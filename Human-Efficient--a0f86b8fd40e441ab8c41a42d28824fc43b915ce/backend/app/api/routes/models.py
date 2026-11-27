from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import ModelRun, ModelMetric, DatasetVersion, ClassMetric
from app.services.model_service import list_models, model_detail
router = APIRouter(prefix="/models", tags=["models"])

@router.get("")
def get_models(db: Session = Depends(get_db)):
    return list_models(db)

@router.get("/{model_id}")
def get_model(model_id: str, db: Session = Depends(get_db)):
    data = model_detail(db, model_id)
    if not data: raise HTTPException(404, "Model not found")
    return data
