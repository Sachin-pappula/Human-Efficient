import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import SampleEvidencePanel from '../components/SampleEvidencePanel.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import LoadingState from '../components/LoadingState.jsx';
import ErrorState from '../components/ErrorState.jsx';
import api from '../services/api.js';
import { apiAssetUrl } from '../utils/urls.js';


export default function HumanReview() {
  const { id } = useParams();
  const [sample, setSample] = useState(null);
  const [humanLabel, setHumanLabel] = useState('');
  const [comment, setComment] = useState('');
  const [reviewer, setReviewer] = useState('Demo Reviewer');
  const [disagreeReason, setDisagreeReason] = useState('');
  const [decisionMode, setDecisionMode] = useState('LABEL');
  const [submitted, setSubmitted] = useState(null);
  const [savingDecision, setSavingDecision] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let mounted = true;
    setSample(null);
    setError('');
    setHumanLabel('');
    setComment('');
    setDisagreeReason('');
    setDecisionMode('LABEL');
    setSubmitted(null);
    setSavingDecision(null);

    api.getReviewSampleById(id)
      .then((result) => {
        if (!mounted) return;
        setSample(result);
      })
      .catch((err) => {
        if (!mounted) return;
        setError(err?.response?.data?.detail || err?.message || 'Unable to load the sample.');
      });

    return () => { mounted = false; };
  }, [id]);

  if (error) return <PageContainer title="Review sample"><ErrorState message={error} /></PageContainer>;
  if (!sample) return <PageContainer title="Review sample"><LoadingState label="Loading sample…" /></PageContainer>;

  const availableLabels = Array.isArray(sample.availableLabels) ? sample.availableLabels.filter(Boolean) : [];

  const isAlreadyReviewed = ['corrected', 'kept', 'disagreed'].includes(sample.reviewStatus);

  const persistDisagreement = async () => {
    if (!disagreeReason) {
      setError('Select a disagreement reason before saving the DISAGREE decision.');
      return;
    }
    if (!comment.trim()) {
      setError('Add a short explanation before saving the DISAGREE decision.');
      return;
    }

    setSavingDecision('DISAGREE');
    setSubmitted(null);
    setError('');

    try {
      const result = await api.submitDisagreement({
        sampleId: sample.id,
        reviewer: reviewer.trim() || 'Demo Reviewer',
        reason: disagreeReason,
        comment: comment.trim(),
      });

      setSubmitted(result);
      setSample((current) => current ? {
        ...current,
        reviewStatus: result.decision.toLowerCase(),
      } : current);
      setDecisionMode('DISAGREE');
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Unable to save the disagreement.');
    } finally {
      setSavingDecision(null);
    }
  };

  const saveHumanLabel = async () => {
    if (!humanLabel) {
      setError('Choose the label you believe is correct before saving.');
      return;
    }

    // The existing dataset label stays completely server-side. The backend compares
    // the human-selected label with its stored label and determines KEEP vs CORRECT.
    setSavingDecision('LABEL');
    setSubmitted(null);
    setError('');

    try {
      const result = await api.submitHumanLabel({
        sampleId: sample.id,
        humanLabel,
        reviewer: reviewer.trim() || 'Demo Reviewer',
        comment: comment.trim(),
      });

      setSubmitted(result);
      setSample((current) => current ? {
        ...current,
        currentLabel: result.newLabel,
        reviewStatus: result.decision.toLowerCase(),
      } : current);
      setDecisionMode('LABEL');
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Unable to save the human label.');
    } finally {
      setSavingDecision(null);
    }
  };

  const tone = submitted?.decision === 'CORRECT'
    ? 'signal'
    : submitted?.decision === 'DISAGREE'
      ? 'noise'
      : 'info';

  return (
    <PageContainer
      title={`Review ${sample.id}`}
      description="Review the actual image with the model suggestion visible, while the existing dataset label stays hidden to reduce anchoring."
      actions={<Link className="btn btn-secondary" to="/review-queue">Back to queue</Link>}
    >
      {error ? <div className="notice notice-noise mb-2">{error}</div> : null}

      <div className="review-layout">
        <div>
          <Card title="Sample">
            {sample.imageUrl ? (
              <img className="sample-image review-image" src={apiAssetUrl(sample.imageUrl)} alt={`Review sample ${sample.id}`} />
            ) : (
              <div className="sample-art review-art"><span>?</span></div>
            )}

            <div className="model-suggestion-card">
              <span className="muted">Model suggestion</span>
              <strong>{sample.predictedLabel || 'Uncertain'}</strong>
              <span className="muted">Use the image itself to decide the correct class. The existing dataset label is intentionally hidden.</span>
            </div>

            <div className="sample-meta-grid sample-meta-grid-review">
              <span>Model confidence<strong>{Number(sample.confidence || 0).toFixed(3)}</strong></span>
              <span>Priority<strong><StatusBadge tone="noise" label={sample.priority}/></strong></span>
            </div>
          </Card>

          <Card title="Model evidence">
            <SampleEvidencePanel sample={sample} />
          </Card>
        </div>

        <div>
          <Card title="Human review">
            <p className="lead">Choose the label you believe is correct from the image. The model suggestion is only evidence; it is not the final answer. The stored dataset label remains hidden. The system records KEEP when your human label matches that hidden label, or CORRECT when it differs.</p>

            <label className="form-label">Reviewer
              <input
                className="input"
                value={reviewer}
                onChange={(e) => setReviewer(e.target.value)}
                placeholder="Enter reviewer name"
                disabled={Boolean(submitted) || isAlreadyReviewed}
              />
            </label>

            <div className="human-review-choice">
              <div className="model-suggestion-inline">
                <span>Model suggestion</span>
                <strong>{sample.predictedLabel || 'Uncertain'}</strong>
              </div>

              <label className="form-label">
                Your final label
                <select
                  className="input"
                  value={humanLabel}
                  onChange={(e) => {
                    setHumanLabel(e.target.value);
                    setDecisionMode('LABEL');
                    setError('');
                  }}
                  disabled={Boolean(submitted) || isAlreadyReviewed || Boolean(savingDecision)}
                >
                  <option value="">Select the label you believe is correct</option>
                  {availableLabels.map((label) => (
                    <option key={label} value={label}>{label}</option>
                  ))}
                </select>
                <span className="muted field-help">{availableLabels.length ? `${availableLabels.length} dataset classes available` : 'No class catalog is available for this sample.'}</span>
              </label>

              <button
                className="btn btn-primary review-submit-btn"
                type="button"
                onClick={saveHumanLabel}
                disabled={Boolean(submitted) || isAlreadyReviewed || Boolean(savingDecision) || !humanLabel}
              >
                {savingDecision === 'LABEL' ? 'Saving…' : 'Save human label'}
              </button>
            </div>

            <div className="review-disagreement-block">
              <div className="review-section-heading">Disagree with the interpretation?</div>
              <p className="muted">Use DISAGREE when you do not want to change the label through this review and need to record why the model/evidence should not be accepted.</p>

              <label className="form-label">Reason
                <select
                  className="input"
                  value={disagreeReason}
                  onChange={(e) => {
                    setDisagreeReason(e.target.value);
                    setDecisionMode('DISAGREE');
                    setError('');
                  }}
                  disabled={Boolean(submitted) || isAlreadyReviewed || Boolean(savingDecision)}
                >
                  <option value="">Select a reason</option>
                  <option value="Model prediction is wrong">Model prediction is wrong</option>
                  <option value="Image is ambiguous">Image is ambiguous</option>
                  <option value="Image quality is insufficient">Image quality is insufficient</option>
                  <option value="Label definition needs clarification">Label definition needs clarification</option>
                  <option value="Needs a second review">Needs a second review</option>
                </select>
              </label>

              <label className="form-label">Explanation
                <textarea
                  className="input"
                  rows="4"
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="Explain why the model/evidence should not be accepted…"
                  disabled={Boolean(submitted) || isAlreadyReviewed || Boolean(savingDecision)}
                />
              </label>

              <button
                className="btn btn-noise review-submit-btn"
                type="button"
                onClick={persistDisagreement}
                disabled={Boolean(submitted) || isAlreadyReviewed || Boolean(savingDecision) || decisionMode !== 'DISAGREE' || !disagreeReason || !comment.trim()}
              >
                {savingDecision === 'DISAGREE' ? 'Saving DISAGREE…' : 'Save DISAGREE'}
              </button>
            </div>

            {submitted ? (
              <div className={`notice notice-${tone} mt-2`}>
                <strong>{submitted.decision}</strong> saved for {submitted.sampleId} by {submitted.reviewer}.
                {submitted.decision === 'KEEP' ? ' The existing label was confirmed.' : null}
                {submitted.decision === 'CORRECT' ? ' The label was changed to the human-selected label.' : null}
                {submitted.decision === 'DISAGREE' ? ' The label was not changed and the disagreement was recorded.' : null}
                <div className="mt-2 review-next-actions">
                  <Link className="btn btn-secondary btn-small" to="/review-queue">Back to review queue</Link>
                  <Link className="btn btn-small" to="/reviews">View review history</Link>
                </div>
              </div>
            ) : null}
          </Card>

          <Card title="Decision semantics" className="decision-semantics-card">
            <div className="decision-semantics-grid">
              <div className="decision-semantics-item">
                <StatusBadge tone="signal" label="KEEP"/>
                <div><strong>Human label matches the hidden existing label</strong><span>The reviewer selects the correct class from the image; the system records KEEP internally.</span></div>
              </div>
              <div className="decision-semantics-item">
                <StatusBadge tone="info" label="CORRECT"/>
                <div><strong>Human label differs from the hidden existing label</strong><span>The reviewer selects the correct class and the system records the old → new transition.</span></div>
              </div>
              <div className="decision-semantics-item">
                <StatusBadge tone="noise" label="DISAGREE"/>
                <div><strong>Reviewer does not accept the interpretation</strong><span>Select a reason and explain it. The label is not changed.</span></div>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </PageContainer>
  );
}
