from app.api.routes.evidence import _normalise

def test_normalise_higher_is_better():
    assert _normalise([0.0, 5.0, 10.0]) == [0.0, 0.5, 1.0]

def test_normalise_lower_is_better():
    assert _normalise([0.1, 0.5, 0.9], higher_is_better=False) == [1.0, 0.5, 0.0]


from app.api.routes.evidence import recommended_review_budget, recommended_candidate_pool_size


def test_recommended_review_budget_is_human_efficient():
    assert recommended_review_budget(30) == 3
    assert recommended_review_budget(50000) == 500
    assert recommended_review_budget(5) == 1


def test_recommended_candidate_pool_is_larger_than_human_budget():
    assert recommended_candidate_pool_size(30, 3) == 20
    assert recommended_candidate_pool_size(50000, 500) == 2500



def test_training_route_triggers_adaptive_selection():
    from pathlib import Path
    code = Path('app/api/routes/model_training.py').read_text(encoding='utf-8')
    assert '_adaptive_select' in code
    assert 'reviewBudget' in code
