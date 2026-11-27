import json
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import ClassMetric, DatasetVersion, ModelClassCatalog, ModelMetric, ModelRun, AutomaticCorrection
from app.services.serializers import model_to_dict


def list_models(db: Session) -> list[dict]:
    rows = db.scalars(select(ModelRun).order_by(ModelRun.completed_at.desc().nullslast())).all()
    output = []
    for row in rows:
        metric = db.scalar(select(ModelMetric).where(ModelMetric.model_run_id == row.id))
        dv = db.scalar(select(DatasetVersion).where(DatasetVersion.id == row.dataset_version_id))
        output.append(model_to_dict(row, metric, dv.version_number if dv else "v1"))
    return output


def model_detail(db: Session, model_id: str) -> dict:
    model = db.scalar(select(ModelRun).where(ModelRun.id == model_id))
    if not model:
        return {}
    metric = db.scalar(select(ModelMetric).where(ModelMetric.model_run_id == model.id))
    dv = db.scalar(select(DatasetVersion).where(DatasetVersion.id == model.dataset_version_id))
    classes = db.scalars(select(ClassMetric).where(ClassMetric.model_run_id == model.id).order_by(ClassMetric.class_id)).all()
    data = model_to_dict(model, metric, dv.version_number if dv else "v1")
    class_rows = db.scalars(select(ModelClassCatalog).where(ModelClassCatalog.model_run_id == model.id).order_by(ModelClassCatalog.class_id)).all()
    auto_rows = db.scalars(select(AutomaticCorrection).where(AutomaticCorrection.model_run_id == model.id)).all()
    data.update({
        "architecture": "ResNet-18",
        "dataset": dv.id if dv else None,
        "configuration": {"epochs": model.epochs, "batchSize": model.batch_size, "learningRate": model.learning_rate},
        "perClass": [{"classId": c.class_id, "className": c.class_name, "accuracy": c.accuracy, "precision": c.precision, "recall": c.recall, "f1": c.f1} for c in classes],
        "confusionMatrix": json.loads(metric.confusion_matrix) if metric else [],
        "classCatalog": [{"id": c.class_id, "name": c.class_name, "source": c.source} for c in class_rows],
        "automaticCorrections": {
            "total": len(auto_rows),
            "confirmed": sum(1 for item in auto_rows if item.status == "confirmed"),
            "needsHuman": sum(1 for item in auto_rows if item.status == "needs_human"),
        },
    })
    return data
