from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import LabelProvenance
from app.services.serializers import provenance_to_dict
router = APIRouter(prefix="/provenance", tags=["provenance"])

@router.get("")
def list_provenance(db: Session = Depends(get_db)):
    return [provenance_to_dict(p) for p in db.scalars(select(LabelProvenance).order_by(LabelProvenance.timestamp.desc())).all()]
