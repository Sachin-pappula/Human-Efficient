import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import MetricCard from '../components/MetricCard.jsx';
import DataTable from '../components/DataTable.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import LoadingState from '../components/LoadingState.jsx';
import ErrorState from '../components/ErrorState.jsx';
import EmptyState from '../components/EmptyState.jsx';
import api from '../services/api.js';
import { apiAssetUrl, datasetDownloadUrl } from '../utils/urls.js';

export default function DatasetDetails() {
  const { id } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [evidenceFile, setEvidenceFile] = useState(null);
  const [evidenceBudget, setEvidenceBudget] = useState('');
  const [rankBy, setRankBy] = useState('suspicion_score');
  const [evidenceMessage, setEvidenceMessage] = useState('');
  const [evidenceError, setEvidenceError] = useState('');
  const [evidenceBusy, setEvidenceBusy] = useState(false);
  const [artifactFiles, setArtifactFiles] = useState([]);
  const [artifactBusy, setArtifactBusy] = useState(false);
  const [artifactMessage, setArtifactMessage] = useState('');
  const [artifactError, setArtifactError] = useState('');
  const [adaptiveBusy, setAdaptiveBusy] = useState(false);
  const [adaptiveMessage, setAdaptiveMessage] = useState('');
  const [adaptiveError, setAdaptiveError] = useState('');
  const [candidatePoolSize, setCandidatePoolSize] = useState('');

  useEffect(() => {
    let mounted = true;
    setData(null);
    setError('');
    api.getDatasetById(id)
      .then((result) => mounted && setData(result))
      .catch((err) => mounted && setError(err?.response?.data?.detail || err?.message || 'Unable to load dataset details.'));
    return () => { mounted = false; };
  }, [id]);

  if (error) {
    return (
      <PageContainer title="Dataset details">
        <ErrorState message={error} />
      </PageContainer>
    );
  }

  if (!data) {
    return (
      <PageContainer title="Dataset details">
        <LoadingState label="Loading dataset details…" />
      </PageContainer>
    );
  }

  const classDistribution = Array.isArray(data.classDistribution) ? data.classDistribution : [];
  const versions = Array.isArray(data.versions) ? data.versions : [];
  const processingHistory = Array.isArray(data.processingHistory) ? data.processingHistory : [];
  const recommendedBudget = data.samples ? Math.min(Number(data.samples), Math.max(1, Math.min(500, Math.ceil(Number(data.samples) * 0.10)))) : 1;
  const recommendedPool = data.samples ? Math.min(Number(data.samples), Math.max(recommendedBudget * 5, Math.min(20, Number(data.samples)))) : 1;

  const handleArtifactImport = async () => {
    if (!artifactFiles.length) {
      setArtifactError('Choose one or more Phase 2–6 CSV, JSON, or NPZ artifacts.');
      return;
    }
    setArtifactBusy(true);
    setArtifactError('');
    setArtifactMessage('');
    const form = new FormData();
    form.append('dataset_id', data.id);
    artifactFiles.forEach((file) => form.append('files', file));
    form.append('rank_by', rankBy);
    if (evidenceBudget) form.append('review_budget', evidenceBudget);
    try {
      const result = await api.importEvidenceArtifacts(form);
      setArtifactMessage(`${result.evidenceImported} matched evidence rows imported from ${result.sources.length} artifact(s). ${result.selected} samples selected for ${result.reviewRound}.`);
      setArtifactFiles([]);
      setData(null);
      setData(await api.getDatasetById(id));
    } catch (err) {
      setArtifactError(err?.response?.data?.detail || err?.message || 'Unable to import model artifacts.');
    } finally {
      setArtifactBusy(false);
    }
  };

  const handleAdaptiveImport = async () => {
    if (!artifactFiles.length) {
      setAdaptiveError('Choose one or more Phase 2–6 CSV, JSON, or NPZ artifacts first.');
      return;
    }
    setAdaptiveBusy(true);
    setAdaptiveError('');
    setAdaptiveMessage('');
    const form = new FormData();
    form.append('dataset_id', data.id);
    artifactFiles.forEach((file) => form.append('files', file));
    if (evidenceBudget) form.append('review_budget', evidenceBudget);
    if (candidatePoolSize) form.append('candidate_pool_size', candidatePoolSize);
    try {
      const result = await api.importAdaptiveArtifacts(form);
      setAdaptiveMessage(`Adaptive prioritization completed: ${result.evidenceImported} evidence rows imported, ${result.candidatePool} candidates considered, ${result.selected} selected for ${result.reviewRound}.`);
      setArtifactFiles([]);
      setData(await api.getDatasetById(id));
    } catch (err) {
      setAdaptiveError(err?.response?.data?.detail || err?.message || 'Unable to run adaptive prioritization.');
    } finally {
      setAdaptiveBusy(false);
    }
  };

  const handleEvidenceImport = async () => {
    if (!evidenceFile) {
      setEvidenceError('Choose a CSV or JSON model-evidence file first.');
      return;
    }
    setEvidenceBusy(true);
    setEvidenceError('');
    setEvidenceMessage('');
    const form = new FormData();
    form.append('dataset_id', data.id);
    form.append('file', evidenceFile);
    form.append('rank_by', rankBy);
    if (evidenceBudget) form.append('review_budget', evidenceBudget);
    try {
      const result = await api.importEvidence(form);
      setEvidenceMessage(`${result.evidenceImported} evidence rows imported. ${result.selected} samples selected for ${result.reviewRound}.`);
      setData(null);
      const refreshed = await api.getDatasetById(id);
      setData(refreshed);
    } catch (err) {
      setEvidenceError(err?.response?.data?.detail || err?.message || 'Unable to import model evidence.');
    } finally {
      setEvidenceBusy(false);
    }
  };

  return (
    <PageContainer
      title={data.name}
      description={data.description}
      actions={<div className="review-actions"><a className="btn btn-signal" href={datasetDownloadUrl(data.id, data.activeVersion)} download>Download current dataset</a><Link className="btn btn-primary" to={`/datasets/${data.id}/compatibility`}>Check class compatibility</Link><Link className="btn btn-primary" to={`/train-predict?dataset=${data.id}`}>Train & Predict</Link><Link className="btn btn-secondary" to="/datasets">Back to datasets</Link></div>}
    >
      <div className="metric-grid compact">
        <MetricCard label="Samples" value={Number(data.samples || 0).toLocaleString()} />
        <MetricCard label="Classes" value={data.classes ?? 0} />
        <MetricCard label="Noise rate" value={data.noiseEstimated ? Number(data.noiseRate || 0).toFixed(1) : "Not estimated"} unit={data.noiseEstimated ? "%" : ""} footnote={data.noiseSource && data.noiseSource !== "not_available" ? `Source: ${data.noiseSource}` : "No clean/noise reference was supplied."} />
        <MetricCard label="Current version" value={data.version || 'v1'} />
      </div>

      <div className="content-grid two-col">
        <Card title="Class distribution">
          {classDistribution.length ? (
            <DataTable
              rows={classDistribution}
              columns={[
                { key: 'className', label: 'Class' },
                { key: 'count', label: 'Samples', render: (r) => Number(r.count || 0).toLocaleString() },
                { key: 'reviewed', label: 'Reviewed', render: (r) => Number(r.reviewed || 0).toLocaleString() },
              ]}
            />
          ) : <EmptyState title="No class distribution available" description="This dataset version has no class-level sample records yet." />}
        </Card>

        <Card title="Processing history">
          {processingHistory.length ? (
            <ul className="activity-list">
              {processingHistory.map((item, index) => {
                const status = typeof item === 'string' ? 'done' : (item.status || 'pending');
                const label = typeof item === 'string' ? item : item.label;
                const detail = typeof item === 'string' ? '' : item.detail;
                const tone = status === 'done' ? 'signal' : status === 'pending' ? 'caution' : 'info';
                return (
                  <li key={index}>
                    <StatusBadge tone={tone} label={status} />
                    <span>{label}{detail ? ` — ${detail}` : ''}</span>
                  </li>
                );
              })}
            </ul>
          ) : <EmptyState title="No processing history" />}
        </Card>
      </div>

      {data.isSeededDemo && <div className="notice notice-signal mt-2">This is seeded CIFAR-10 research/demo data; it was not uploaded through this account.</div>}

      {data.reviewRound ? <div className="mt-2"><Link className="btn btn-secondary" to={`/review-queue?dataset=${data.id}`}>Open current review queue ({data.reviewRound})</Link></div> : null}

      <Card title="Dataset sample preview">
        {Array.isArray(data.samplePreview) && data.samplePreview.length ? (
          <div className="sample-preview-grid">
            {data.samplePreview.map((sample) => (
              <Link key={sample.id} to={`/samples/${sample.id}`} className="sample-preview-card">
                {sample.imageUrl ? (
                  <img
                    src={apiAssetUrl(sample.imageUrl)}
                    alt={sample.currentLabel}
                    className="sample-preview-image"
                    loading="lazy"
                  />
                ) : (
                  <div className="sample-preview-placeholder">{(sample.currentLabel || '?').slice(0, 1).toUpperCase()}</div>
                )}
                <div className="sample-preview-meta">
                  <strong>{sample.originalSampleId}</strong>
                  <span>{sample.currentLabel}</span>
                </div>
              </Link>
            ))}
          </div>
        ) : classDistribution.length ? (
          <div className="class-chip-row">{classDistribution.map((item) => <span className="tag" key={item.className}>{item.className}: {item.count}</span>)}</div>
        ) : (
          <EmptyState title="No sample records available" description="The dataset is registered, but individual sample records have not been created yet." />
        )}
        {Array.isArray(data.samplePreview) && data.samplePreview.length ? (
          <div className="mt-2"><Link className="link" to={`/samples?dataset=${data.id}`}>Open all samples</Link></div>
        ) : null}
      </Card>

      <Card title="Candidate scoring / model evidence">
        <p className="muted">Import evidence generated by your trained model/Colab pipeline. Every matched sample is scored, but only the highest-risk subset enters the human review queue. The platform does not fabricate model scores for uploaded datasets.</p>
        <div className="form-grid two-col">
          <label className="form-label">Evidence file (CSV or JSON)
            <input className="input" type="file" accept=".csv,.json" onChange={(e) => setEvidenceFile(e.target.files?.[0] || null)} />
          </label>
          <label className="form-label">Rank candidates by
            <select className="input" value={rankBy} onChange={(e) => setRankBy(e.target.value)}>
              <option value="suspicion_score">Suspicion score</option>
              <option value="loss">Loss</option>
              <option value="uncertainty">Uncertainty</option>
              <option value="influence_score">Influence</option>
              <option value="diversity_score">Diversity</option>
            </select>
          </label>
          <label className="form-label">Review budget (optional — leave blank for the automatic high-risk budget)
            <input className="input" type="number" min="1" value={evidenceBudget} onChange={(e) => setEvidenceBudget(e.target.value)} placeholder={`Default: top ${recommendedBudget.toLocaleString()} high-risk sample(s)`} />
          </label>
        </div>
        <button className="btn mt-2" type="button" onClick={handleEvidenceImport} disabled={evidenceBusy}>
          {evidenceBusy ? 'Importing evidence…' : 'Import model evidence & create review queue'}
        </button>
        {evidenceMessage ? <div className="notice notice-signal mt-2">{evidenceMessage}</div> : null}
        {evidenceError ? <div className="notice notice-noise mt-2">{evidenceError}</div> : null}
      </Card>

      <Card title="Import Colab research artifacts">
        <p className="muted">Import the saved Phase 2–6 model evidence directly from Colab artifacts. NPZ files are merged by sample_id; oracle/clean labels are not imported into ranking state.</p>
        <div className="form-grid two-col">
          <label className="form-label">Artifacts (CSV / JSON / NPZ)
            <input className="input" type="file" multiple accept=".csv,.json,.npz" onChange={(e) => setArtifactFiles(Array.from(e.target.files || []))} />
          </label>
          <div className="form-label">Selected files
            <div className="muted">{artifactFiles.length ? artifactFiles.map((f) => f.name).join(', ') : 'None selected'}</div>
          </div>
        </div>
        <button className="btn mt-2" type="button" onClick={handleArtifactImport} disabled={artifactBusy}>
          {artifactBusy ? 'Importing Colab artifacts…' : 'Import Colab artifacts & create review queue'}
        </button>
        {artifactMessage ? <div className="notice notice-signal mt-2">{artifactMessage}</div> : null}
        {artifactError ? <div className="notice notice-noise mt-2">{artifactError}</div> : null}
      </Card>

      <Card title="Run adaptive prioritization">
        <p className="muted">The model scores every matched sample first. Only the highest-risk subset is sent to a human reviewer. By default the platform selects about 10% of the scored samples (capped at 500) and uses a larger candidate pool for Stage-2 re-ranking. No oracle/clean label is used for selection.</p>
        <div className="form-grid two-col">
          <label className="form-label">Review budget
            <input className="input" type="number" min="1" value={evidenceBudget} onChange={(e) => setEvidenceBudget(e.target.value)} placeholder={`Default: ${recommendedBudget.toLocaleString()} of ${Number(data.samples || 0).toLocaleString()} samples`} />
          </label>
          <label className="form-label">Candidate pool size
            <input className="input" type="number" min="1" value={candidatePoolSize} onChange={(e) => setCandidatePoolSize(e.target.value)} placeholder={`Default candidate pool: ${recommendedPool.toLocaleString()}`} />
          </label>
        </div>
        <button className="btn" type="button" onClick={handleAdaptiveImport} disabled={adaptiveBusy || !artifactFiles.length}>
          {adaptiveBusy ? 'Running adaptive prioritization…' : 'Run adaptive prioritization on selected artifacts'}
        </button>
        {adaptiveMessage ? <div className="notice notice-signal mt-2">{adaptiveMessage}</div> : null}
        {adaptiveError ? <div className="notice notice-noise mt-2">{adaptiveError}</div> : null}
        {data.reviewRound ? <div className="mt-2"><Link className="link" to={`/adaptive?dataset=${data.id}`}>Open adaptive results for {data.reviewRound}</Link></div> : null}
      </Card>

      {data.reviewSummary ? (
        <Card title={`Review round ${data.reviewSummary.reviewRound} summary`}>
          <div className="metric-grid compact">
            <MetricCard label="Candidate pool" value={Number(data.reviewSummary.candidatePoolCount || 0).toLocaleString()} />
            <MetricCard label="Selected" value={Number(data.reviewSummary.selectedCount || 0).toLocaleString()} />
            <MetricCard label="Reviewed" value={Number(data.reviewSummary.reviewedCount || 0).toLocaleString()} />
            <MetricCard label="Corrected" value={Number(data.reviewSummary.correctedCount || 0).toLocaleString()} />
            <MetricCard label="Kept" value={Number(data.reviewSummary.keptCount || 0).toLocaleString()} />
            <MetricCard label="Disagreed" value={Number(data.reviewSummary.disagreedCount || 0).toLocaleString()} />
            <MetricCard label="Completion" value={Number(data.reviewSummary.completionPct || 0).toFixed(1)} unit="%" />
            <MetricCard label="Correction yield" value={Number(data.reviewSummary.correctionYield || 0).toFixed(1)} unit="%" />
          </div>
        </Card>
      ) : null}

      {versions.some((v) => v.parent) ? (
        <div className="notice notice-signal mt-2">This dataset has a reviewed successor version. New versions intentionally start without model evidence until a new model run/artifact import is available.</div>
      ) : null}

      <Card title="Dataset versions">
        {versions.length ? (
          <DataTable
            rows={versions}
            columns={[
              { key: 'version', label: 'Version', render: (r) => <span className="mono">{r.version}</span> },
              { key: 'parent', label: 'Parent', render: (r) => r.parent || '—' },
              { key: 'samples', label: 'Samples', render: (r) => Number(r.samples || 0).toLocaleString() },
              { key: 'noiseRate', label: 'Noise', render: (r) => r.noiseEstimated ? `${Number(r.noiseRate || 0).toFixed(1)}%` : 'Not estimated' },
              { key: 'created', label: 'Created' },
              { key: 'note', label: 'Notes' },
            ]}
          />
        ) : <EmptyState title="No dataset versions available" />}
      </Card>
    </PageContainer>
  );
}
