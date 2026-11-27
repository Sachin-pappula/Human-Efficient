import io

import numpy as np

from app.api.routes.evidence import _normalise_sample_key, _records_from_npz


def test_normalise_sample_key_matches_zero_padded_ids():
    assert _normalise_sample_key('S0001') == _normalise_sample_key('S00001')
    assert _normalise_sample_key('12') == _normalise_sample_key('00012')


def test_phase4_npz_artifact_is_parsed():
    buffer = io.BytesIO()
    np.savez(
        buffer,
        sample_id=np.array(['S0001', 'S0002']),
        uncertainty=np.array([0.2, 0.8]),
        suspicion_score=np.array([0.4, 0.9]),
        rank_position=np.array([2, 1]),
    )
    records, phase = _records_from_npz(buffer.getvalue(), 'phase4_suspicion_scores.npz')
    assert phase == 'Phase 4 suspicion evidence'
    assert len(records) == 2
    assert records[1]['suspicion_score'] == 0.9
    assert records[1]['uncertainty'] == 0.8
