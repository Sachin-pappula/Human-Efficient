import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import MetricCard from '../components/MetricCard.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import ConfusionMatrix from '../components/ConfusionMatrix.jsx';
import LoadingState from '../components/LoadingState.jsx';
import DataTable from '../components/DataTable.jsx';
import api from '../services/api.js';

export default function ModelDetails() {
  const { id } = useParams();
  const [model, setModel] = useState(null);
  const [evaluation, setEvaluation] = useState(null);
  const [corrections, setCorrections] = useState([]);
  const [rechecking, setRechecking] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const load = useCallback(() => {
    setError('');
    return Promise.all([api.getModelById(id), api.getEvaluationByModel(id), api.getAutomaticCorrections(id)])
      .then(([m, e, c]) => { setModel(m); setEvaluation(e); setCorrections(Array.isArray(c) ? c : []); })
      .catch((err) => setError(err?.response?.data?.detail || err?.message || 'Unable to load model details.'));
  }, [id]);

  useEffect(() => { load(); }, [load]);

  const recheck = async () => {
    setRechecking(true);
    setError('');
    setMessage('');
    try {
      const result = await api.recheckAutomaticCorrections(id);
      setMessage(`Recheck completed for ${Object.keys(result.results || {}).length} automatic-correction candidate(s).`);
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Automatic correction recheck failed.');
    } finally {
      setRechecking(false);
    }
  };

  if (error && (!model || !evaluation)) {
    return <PageContainer title="Model details"><div className="notice notice-noise">{error}</div><button className="btn btn-secondary mt-2" onClick={load}>Retry</button></PageContainer>;
  }
  if (!model || !evaluation) {
    return <PageContainer title="Model details"><LoadingState label="Loading model details…" /></PageContainer>;
  }

  const labels = (evaluation.perClass || []).map((x) => x.className);
  const m = evaluation.metrics || {};
  const needsHuman = corrections.filter((row) => row.status === 'needs_human');
  return <PageContainer title={model.name} description={model.notes || 'Model run details and evaluation lineage.'} actions={<Link className="btn btn-secondary" to="/models">Back to model runs</Link>}>
    {error ? <div className="notice notice-noise mb-2">{error}</div> : null}
    {message ? <div className="notice notice-signal mb-2">{message}</div> : null}
    <div className="metric-grid compact">
      <MetricCard label="Accuracy" value={Number(m.accuracy || 0).toFixed(4) === '0.0000' ? '0.0' : (Number(m.accuracy || 0) * 100).toFixed(2)} unit="%" />
      <MetricCard label="Macro-F1" value={(Number(m.macroF1 || 0) * 100).toFixed(2)} unit="%" />
      <MetricCard label="Class gap" value={(Number(m.classGap || 0) * 100).toFixed(1)} unit="%" />
      <MetricCard label="Training time" value={Number(model.trainingTime || 0).toFixed(1)} unit="s" />
      <MetricCard label="Known classes" value={Number(model.classCatalog?.length || 0)} />
      <MetricCard label="Auto-corrections" value={Number(model.automaticCorrections?.confirmed || 0)} />
    </div>
    <Card title="Run status"><div className="detail-list"><div><dt>Status</dt><dd><StatusBadge tone={model.status === 'completed' ? 'signal' : 'caution'} label={model.status} /></dd></div><div><dt>Model version</dt><dd>{model.version}</dd></div><div><dt>Dataset version</dt><dd>{model.datasetVersion || '—'}</dd></div></div></Card>
    <div className="content-grid two-col">
      <Card title="Training configuration"><div className="detail-list"><div><dt>Architecture</dt><dd>{model.architecture || 'ResNet-18'}</dd></div><div><dt>Dataset version</dt><dd>{model.datasetVersion}</dd></div><div><dt>Parent</dt><dd>{model.parent || '—'}</dd></div><div><dt>Epochs</dt><dd>{model.epochs}</dd></div><div><dt>Batch size</dt><dd>{model.batchSize}</dd></div><div><dt>Learning rate</dt><dd>{model.learningRate}</dd></div></div></Card>
      <Card title="Model class registry"><div className="class-chip-row">{(model.classCatalog || []).map((row) => <span className="tag" key={`${row.id}-${row.name}`}>{row.name}</span>)}</div><p className="muted mt-2">The backend stores the exact class catalog for this model version.</p></Card>
    </div>
    <Card title="Automatic corrections">
      <div className="button-row mb-2">
        <StatusBadge tone={needsHuman.length ? 'caution' : 'signal'} label={`${needsHuman.length} still need human review`} />
        {needsHuman.length ? <button className="btn btn-secondary" onClick={recheck} disabled={rechecking}>{rechecking ? 'Rechecking…' : 'Recheck unresolved corrections'}</button> : null}
      </div>
      {corrections.length ? <DataTable rows={corrections} columns={[{key:'sampleId',label:'Sample'},{key:'oldLabel',label:'Old'},{key:'proposedLabel',label:'Proposed'},{key:'status',label:'Status',render:r=><StatusBadge tone={r.status==='confirmed'?'signal':'caution'} label={r.status}/>} ,{key:'confidence',label:'Confidence',render:r=>`${(Number(r.confidence||0)*100).toFixed(1)}%`},{key:'recheckPrediction',label:'Recheck'},{key:'recheckConfidence',label:'Recheck confidence',render:r=>`${(Number(r.recheckConfidence||0)*100).toFixed(1)}%`}]} /> : <div className="muted">No automatic correction candidates were generated for this model run.</div>}
    </Card>
    <Card title="Confusion matrix">{evaluation.confusionMatrix?.length ? <ConfusionMatrix matrix={evaluation.confusionMatrix} labels={labels} /> : <div className="muted">No confusion matrix was stored for this model.</div>}</Card>
  </PageContainer>;
}
