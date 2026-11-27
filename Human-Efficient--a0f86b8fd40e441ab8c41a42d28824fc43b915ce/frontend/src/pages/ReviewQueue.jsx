import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import MetricCard from '../components/MetricCard.jsx';
import DataTable from '../components/DataTable.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import LoadingState from '../components/LoadingState.jsx';
import api from '../services/api.js';
import { useReviewContext } from '../context/ReviewContext.jsx';
import { apiAssetUrl, datasetDownloadUrl } from '../utils/urls.js';


export default function ReviewQueue() {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [actionBusy, setActionBusy] = useState(false);
  const [actionMessage, setActionMessage] = useState('');
  const [actionError, setActionError] = useState('');
  const [createdVersionId, setCreatedVersionId] = useState('');
  const [finalized, setFinalized] = useState(false);
  const [searchParams] = useSearchParams();
  const datasetId = searchParams.get('dataset');
  const { version } = useReviewContext();

  const loadQueue = () => {
    setLoading(true);
    setError('');
    api.getReviewQueue(datasetId)
      .then(setRows)
      .catch((err) => setError(err?.response?.data?.detail || err?.message || 'Unable to load review queue.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadQueue();
  }, [version, datasetId]);

  const round = rows[0] || null;
  const resolvedDatasetId = datasetId || round?.datasetId || '';
  const roundStatus = round?.reviewRoundStatus || null;
  const selectedCount = round?.selectedCount || rows.length;
  const candidatePoolCount = round?.candidatePoolCount || selectedCount;
  const reviewed = useMemo(() => rows.filter((r) => ['corrected', 'kept', 'disagreed'].includes(r.reviewStatus)).length, [rows]);
  const pending = rows.filter((r) => r.reviewStatus === 'pending').length;
  const corrected = rows.filter((r) => r.reviewStatus === 'corrected').length;
  const kept = rows.filter((r) => r.reviewStatus === 'kept').length;
  const disagreed = rows.filter((r) => r.reviewStatus === 'disagreed').length;
  const correctionYield = reviewed ? (corrected / reviewed) * 100 : 0;

  const finalize = async () => {
    if (!round?.reviewRoundId) return;
    setActionBusy(true);
    setActionMessage('');
    setActionError('');
    try {
      const result = await api.finalizeReviewRound(round.reviewRoundId);
      setCreatedVersionId(result.newVersionId || '');
      setActionMessage(`${result.newVersion} created successfully. The complete corrected dataset is now available for download.`);
      setFinalized(true);
    } catch (err) {
      setActionError(err?.response?.data?.detail || err?.message || 'Unable to finalize the review round.');
    } finally {
      setActionBusy(false);
    }
  };

  if (loading) {
    return <PageContainer title="Review Queue"><LoadingState label="Loading review queue…" /></PageContainer>;
  }

  if (error) {
    return <PageContainer title="Review Queue"><div className="notice notice-noise">{error}</div></PageContainer>;
  }

  if (!rows.length) {
    return (
      <PageContainer title="Review Queue">
        <Card title="Review queue">
          <p className="muted">No human-review round has been created for this dataset yet. Candidate scoring must complete before samples enter the review queue.</p>
        </Card>
      </PageContainer>
    );
  }

  const canFinalize = !finalized && roundStatus === 'completed' && pending === 0 && selectedCount > 0;

  return (
    <PageContainer
      title="Review Queue"
      description="A prioritized queue for human review. The reviewer sees the image and model evidence, while the stored dataset label remains hidden."
      actions={canFinalize ? <button className="btn" type="button" onClick={finalize} disabled={actionBusy}>{actionBusy ? 'Creating dataset version…' : 'Create next dataset version'}</button> : null}
    >
      <div className="metric-grid compact">
        <MetricCard label="Candidate pool" value={candidatePoolCount} />
        <MetricCard label="Selected" value={rows.length} />
        <MetricCard label="Pending" value={pending} />
        <MetricCard label="Reviewed" value={reviewed} />
        <MetricCard label="Corrected" value={corrected} />
        <MetricCard label="Kept" value={kept} />
        <MetricCard label="Disagreed" value={disagreed} />
        <MetricCard label="Correction yield" value={correctionYield.toFixed(2)} unit="%" footnote={reviewed ? `${corrected} corrections / ${reviewed} reviewed` : 'No reviews completed yet'} />
      </div>

      <Card title="Review round status">
        <div className="inline-status-row">
          <StatusBadge tone={roundStatus === 'completed' ? 'signal' : 'caution'} label={roundStatus || 'active'} />
          <span>Round <strong>{round.reviewRound}</strong> — {reviewed} reviewed of {selectedCount} selected.</span>
        </div>
        {roundStatus === 'completed' ? (
          <p className="muted mt-2">The review round is complete. Create the next dataset version to preserve the corrected labels as a new version. Model evidence is reset for the new version because a new model run has not yet been performed.</p>
        ) : (
          <p className="muted mt-2">Finish reviewing every selected sample before creating the next dataset version.</p>
        )}
        {actionMessage ? <div className="notice notice-signal mt-2"><div>{actionMessage}</div>{resolvedDatasetId ? <div className="review-actions mt-2"><a className="btn btn-signal btn-small" href={datasetDownloadUrl(resolvedDatasetId, createdVersionId)} download>Download corrected dataset</a><Link className="btn btn-secondary btn-small" to={`/datasets/${resolvedDatasetId}`}>Open dataset</Link></div> : null}</div> : null}
        {actionError ? <div className="notice notice-noise mt-2">{actionError}</div> : null}
      </Card>

      <Card title="Prioritized review queue">
        <DataTable
          rows={rows}
          columns={[
            { key: 'rank', label: 'Priority', render: (r) => <span className="mono">#{r.rank}</span> },
            { key: 'image', label: 'Image', render: (r) => r.imageUrl ? <img className="table-thumb" src={apiAssetUrl(r.imageUrl)} alt={`Review sample ${r.id}`} /> : <span className="sample-preview-placeholder small">?</span> },
            { key: 'id', label: 'Sample', render: (r) => <Link className="link mono" to={`/review-queue/${r.id}`}>{r.id}</Link> },
            { key: 'predictedLabel', label: 'Model suggestion' },
            { key: 'confidence', label: 'Confidence', render: (r) => Number(r.confidence || 0).toFixed(3) },
            { key: 'loss', label: 'Loss', render: (r) => Number(r.loss || 0).toFixed(3) },
            { key: 'suspicionScore', label: 'Suspicion', render: (r) => Number(r.suspicionScore || 0).toFixed(3) },
            { key: 'influenceScore', label: 'Influence', render: (r) => Number(r.influenceScore || 0).toFixed(3) },
            { key: 'diversityScore', label: 'Diversity', render: (r) => Number(r.diversityScore || 0).toFixed(3) },
            { key: 'reviewStatus', label: 'Status', render: (r) => <StatusBadge tone={r.reviewStatus === 'corrected' ? 'signal' : r.reviewStatus === 'kept' ? 'info' : r.reviewStatus === 'disagreed' ? 'noise' : 'caution'} label={r.reviewStatus} /> },
            { key: 'action', label: '', render: (r) => <Link className="btn btn-secondary btn-small" to={`/review-queue/${r.id}`}>Review</Link> },
          ]}
        />
      </Card>
    </PageContainer>
  );
}
