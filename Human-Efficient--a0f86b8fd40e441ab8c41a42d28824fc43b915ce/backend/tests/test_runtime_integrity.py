from app.api.routes.datasets import DatasetVersion
from app.api.routes.evidence import recommended_candidate_pool_size, recommended_review_budget


def test_dataset_version_model_is_imported():
    assert DatasetVersion.__name__ == "DatasetVersion"


def test_human_review_budget_is_small_for_demo_dataset():
    assert recommended_review_budget(60) == 6
    assert recommended_candidate_pool_size(60, 6) == 30


def test_human_review_budget_scales_and_caps():
    assert recommended_review_budget(1) == 1
    assert recommended_review_budget(100) == 10
    assert recommended_review_budget(10000) == 500
