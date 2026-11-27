import { useEffect, useState } from 'react';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import MetricCard from '../components/MetricCard.jsx';
import DataTable from '../components/DataTable.jsx';
import ConfusionMatrix from '../components/ConfusionMatrix.jsx';
import LoadingState from '../components/LoadingState.jsx';
import EmptyState from '../components/EmptyState.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import api from '../services/api.js';

export default function Evaluation() {
  const [evaluation, setEvaluation] = useState(null);
  const [datasets, setDatasets] = useState([]);
  const [file, setFile] = useState(null);
  const [modelVersion, setModelVersion] = useState('');
  const [datasetVersionId, setDatasetVersionId] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const [evalData, datasetData] = await Promise.all([
        api.getEvaluation(),
        api.getDatasets(),
      ]);
      setEvaluation(evalData);
      setDatasets(datasetData || []);
      if (!datasetVersionId && datasetData?.length) {
        setDatasetVersionId(datasetData[0].activeVersionId || '');
      }
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Unable to load evaluation data.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const handleImport = async () => {
    if (!file || !modelVersion.trim() || !datasetVersionId) {
      setError('Select an evaluation JSON/CSV file, model version, and dataset version.');
      return;
    }
    setBusy(true);
    setMessage('');
    setError('');
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('model_version', modelVersion.trim());
      form.append('dataset_version_id', datasetVersionId);
      const result = await api.importEvaluation(form);
      setMessage(`Imported evaluation for ${result.model?.version || modelVersion}.`);
      setFile(null);
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Evaluation import failed.');
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return <PageContainer title="Evaluation"><LoadingState label="Loading evaluation…" /></PageContainer>;
  }
  if (error && !evaluation) {
    return <PageContainer title="Evaluation"><div className="notice notice-noise">{error}</div></PageContainer>;
  }

  const metrics = evaluation?.metrics || {};
  const model = evaluation?.model;
  const labels = (evaluation?.perClass || []).map((x) => x.className);

  return (
    <PageContainer title="Evaluation" description="Descriptive model metrics, class-level performance, review effort, and imported research evaluation results.">
      {error ? <div className="notice notice-noise mb-2">{error}</div> : null}
      {message ? <div className="notice notice-signal mb-2">{message}</div> : null}

      <Card title="Current evaluation">
        {model ? (
          <div className="detail-grid">
            <div><dt>Model</dt><dd>{model.version}</dd></div>
            <div><dt>Status</dt><dd><StatusBadge tone={model.status === 'completed' ? 'signal' : 'caution'} label={model.status} /></dd></div>
            <div><dt>Dataset version</dt><dd>{model.datasetVersion || '—'}</dd></div>
          </div>
        ) : <EmptyState title="No model evaluation available" description="Import a real evaluation artifact or create a model run first." />}
      </Card>

      <div className="metric-grid compact">
        <MetricCard label="Accuracy" value={(Number(metrics.accuracy || 0) * 100).toFixed(2)} unit="%" />
        <MetricCard label="Macro-F1" value={(Number(metrics.macroF1 || 0) * 100).toFixed(2)} unit="%" />
        <MetricCard label="Precision" value={(Number(metrics.precision || 0) * 100).toFixed(2)} unit="%" />
        <MetricCard label="Recall" value={(Number(metrics.recall || 0) * 100).toFixed(2)} unit="%" />
        <MetricCard label="Class gap" value={(Number(metrics.classGap || 0) * 100).toFixed(1)} unit="%" />
        <MetricCard label="Review effort" value={Number(metrics.reviewEffort || 0).toLocaleString()} />
        <MetricCard label="Compute time" value={Number(metrics.computeTime || 0).toFixed(1)} unit="s" />
      </div>

      <Card title="Import real evaluation artifact" description="Use this for metrics produced by the actual training/evaluation pipeline. No metric is fabricated by the UI.">
        <div className="form-grid two-col">
          <label className="form-label">Model version
            <input className="input" value={modelVersion} onChange={(e) => setModelVersion(e.target.value)} placeholder="e.g. ResNet-18 V2" />
          </label>
          <label className="form-label">Dataset version
            <select className="input" value={datasetVersionId} onChange={(e) => setDatasetVersionId(e.target.value)}>
              <option value="">Select dataset version</option>
              {datasets.map((d) => <option key={d.activeVersionId || d.id} value={d.activeVersionId || ''}>{d.name} — {d.version}</option>)}
            </select>
          </label>
          <label className="form-label">Evaluation JSON / CSV
            <input className="input" type="file" accept=".json,.csv" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          </label>
        </div>
        <button className="btn mt-2" type="button" disabled={busy || !file} onClick={handleImport}>
          {busy ? 'Importing evaluation…' : 'Import evaluation results'}
        </button>
        <p className="muted mt-2">Expected fields include accuracy, macro_f1, precision, recall, class_gap, optional review_effort, compute_time, confusion_matrix and per_class.</p>
      </Card>

      <div className="content-grid two-col">
        <Card title="Per-class metrics">
          {evaluation?.perClass?.length ? (
            <DataTable rows={evaluation.perClass} columns={[
              { key: 'className', label: 'Class' },
              { key: 'accuracy', label: 'Accuracy', render: (r) => `${(r.accuracy * 100).toFixed(1)}%` },
              { key: 'precision', label: 'Precision', render: (r) => `${(r.precision * 100).toFixed(1)}%` },
              { key: 'recall', label: 'Recall', render: (r) => `${(r.recall * 100).toFixed(1)}%` },
              { key: 'f1', label: 'F1', render: (r) => `${(r.f1 * 100).toFixed(1)}%` },
            ]} />
          ) : <EmptyState title="No per-class metrics" description="The imported evaluation did not provide per-class values." />}
        </Card>
        <Card title="Confusion matrix">
          {evaluation?.confusionMatrix?.length ? <ConfusionMatrix matrix={evaluation.confusionMatrix} labels={labels} /> : <EmptyState title="No confusion matrix" description="The current evaluation record has no confusion matrix." />}
        </Card>
      </div>
    </PageContainer>
  );
}
