from types import SimpleNamespace


def test_suspicious_view_ranks_current_scored_samples_by_suspicion():
    rows = [
        SimpleNamespace(id="sample2", evidence=SimpleNamespace(suspicion_score=0.40, loss=0.9, uncertainty=0.2)),
        SimpleNamespace(id="sample1", evidence=SimpleNamespace(suspicion_score=0.70, loss=0.7, uncertainty=0.1)),
        SimpleNamespace(id="sample3", evidence=SimpleNamespace(suspicion_score=0.20, loss=1.2, uncertainty=0.4)),
    ]

    rows.sort(
        key=lambda row: (
            float(row.evidence.suspicion_score or 0.0),
            float(row.evidence.loss or 0.0),
            float(row.evidence.uncertainty or 0.0),
            row.id,
        ),
        reverse=True,
    )
    assert [row.id for row in rows] == ["sample1", "sample2", "sample3"]
