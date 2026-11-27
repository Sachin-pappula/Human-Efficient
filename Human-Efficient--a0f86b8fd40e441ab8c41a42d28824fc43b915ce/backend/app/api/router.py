from fastapi import APIRouter
from app.api.routes.core import router as core_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.datasets import router as datasets_router
from app.api.routes.samples import router as samples_router
from app.api.routes.reviews import router as reviews_router
from app.api.routes.provenance import router as provenance_router
from app.api.routes.models import router as models_router
from app.api.routes.evaluation import router as evaluation_router
from app.api.routes.comparison import router as comparison_router
from app.api.routes.adaptive import router as adaptive_router
from app.api.routes.experiments import router as experiments_router
from app.api.routes.uploads import router as uploads_router
from app.api.routes.evidence import router as evidence_router
from app.api.routes.model_training import router as model_training_router
from app.api.routes.compatibility import router as compatibility_router

api_router = APIRouter()
for r in [core_router, dashboard_router, datasets_router, samples_router, reviews_router, provenance_router, models_router, evaluation_router, comparison_router, adaptive_router, experiments_router, uploads_router, evidence_router, model_training_router, compatibility_router]:
    api_router.include_router(r)
