import { useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import LoadingState from '../components/LoadingState.jsx';
import ErrorState from '../components/ErrorState.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import api from '../services/api.js';

export default function DatasetCompatibility() {
  const { id } = useParams();
  const [models, setModels] = useState([]);
  const [modelId, setModelId] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState('');
  const [error, setError] = useState('');

  const load = async (chosenModel = modelId) => {
    setLoading(true);
    setError('');
    try {
      const result = await api.getDatasetCompatibility(id, chosenModel || undefined);
      setData(result);
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Compatibility analysis failed.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError('');
    (async () => {
      try {
        const rows = await api.getModelRuns();
        const completed = Array.isArray(rows) ? rows.filter((row) => row.status === 'completed') : [];
        setModels(completed);
        const preferredModel = completed[0]?.id;
        const result = await api.getDatasetCompatibility(id, preferredModel);
        if (!mounted) return;
        setModelId(preferredModel || '');
        setData(result);
      } catch (err) {
        if (mounted) setError(err?.response?.data?.detail || err?.message || 'Compatibility analysis failed.');
      } finally {
        if (mounted) setLoading(false);
      }
    })();
    return () => { mounted = false; };
  }, [id]);

  const sortedWarnings = useMemo(() => (data?.trainingReadiness?.warnings || []).filter(Boolean), [data]);

  const saveMapping = async (mapping, action) => {
    setSaving(`${action}:${mapping.source}`);
    setError('');
    try {
      await api.saveClassMapping({
        datasetVersionId: data.datasetVersionId,
        sourceClass: mapping.source,
        targetClass: action === 'confirm' ? mapping.target : null,
        action,
        reviewer: 'Dataset Owner',
      });
      await load(modelId);
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Unable to save class mapping.');
    } finally {
      setSaving('');
    }
  };

  if (loading && !data) return <PageContainer title="Dataset Compatibility"><LoadingState label="Analyzing dataset classes and model coverage…" /></PageContainer>;
  if (error && !data) return <PageContainer title="Dataset Compatibility"><ErrorState message={error} onRetry={() => load(modelId)} /></PageContainer>;

  return (
    <PageContainer
      title="Dataset Compatibility"
      description="Check which uploaded classes are already covered by the current model, identify new classes, and review possible class-name mappings before training."
    >
      {error ? <div className="notice notice-noise mb-2">{error}</div> : null}
      <div className="content-grid two-col">
        <Card title="Current model">
          <label className="form-stack">Model
            <select className="input" value={modelId} onChange={(e) => { setModelId(e.target.value); load(e.target.value); }}>
              <option value="">No completed model selected</option>
              {models.map((row) => <option key={row.id} value={row.id}>{row.version} · {row.datasetVersion}</option>)}
            </select>
          </label>
          <div className="metric-grid compact mt-2">
            <div className="metric-card"><span className="metric-card-label">Dataset images</span><strong className="metric-card-value">{Number(data?.images || 0).toLocaleString()}</strong></div>
            <div className="metric-card"><span className="metric-card-label">Dataset classes</span><strong className="metric-card-value">{Number(data?.classCount || 0)}</strong></div>
            <div className="metric-card"><span className="metric-card-label">Model classes</span><strong className="metric-card-value">{Number(data?.currentModel?.classCount || 0)}</strong></div>
          </div>
          <div className="notice notice-signal mt-2">
            <strong>Broad visual starting knowledge:</strong> {data?.broadVisualKnowledge?.backbone}. This is visual representation support, not ground truth for uploaded labels.
          </div>
        </Card>

        <Card title="Training readiness">
          <div className="class-chip-row">
            <StatusBadge tone={data?.trainingReadiness?.labelsDetected ? 'signal' : 'noise'} label={data?.trainingReadiness?.labelsDetected ? 'Labels detected' : 'Labels unavailable'} />
            <StatusBadge tone={data?.requiresExpansion ? 'caution' : 'signal'} label={data?.requiresExpansion ? 'Model expansion needed' : 'No new classes'} />
            {data?.requiresMappingConfirmation ? <StatusBadge tone="caution" label="Mapping confirmation needed" /> : null}
          </div>
          {sortedWarnings.length ? <div className="form-stack mt-2">{sortedWarnings.map((warning) => <div key={warning} className="notice notice-caution">{warning}</div>)}</div> : <p className="muted mt-2">No class-count warning was raised by the configured readiness checks.</p>}
          <div className="mt-2"><Link className="btn btn-primary" to={`/train-predict?dataset=${encodeURIComponent(id)}`}>{data?.requiresExpansion ? 'Expand & Train Model' : 'Continue to Training'}</Link></div>
        </Card>
      </div>

      <Card title="Known classes">
        {data?.knownClasses?.length ? (
          <div className="class-chip-row">{data.knownClasses.map((row) => <span className="tag" key={row.name}>{row.name} · {row.count} images · {row.status === 'confirmed' ? 'known' : 'needs confirmation'}</span>)}</div>
        ) : <p className="muted">No completed model class registry is available yet. The next training run will create one.</p>}
      </Card>

      <Card title="New classes">
        {data?.newClasses?.length ? (
          <div className="compatibility-class-grid">{data.newClasses.map((row) => <div className="compatibility-class-card" key={row.name}><div><strong>{row.name}</strong><span>{row.count} image(s)</span></div><StatusBadge tone="caution" label="New class" /></div>)}</div>
        ) : <p className="muted">No genuinely new classes were detected against the selected model.</p>}
      </Card>

      <Card title="Possible class-name mappings" actions={<span className="muted">Mappings are never applied silently.</span>}>
        {data?.possibleMappings?.length ? (
          <div className="form-stack">
            {data.possibleMappings.map((mapping) => (
              <div className="compatibility-map-row" key={`${mapping.source}:${mapping.target}`}>
                <div><strong>{mapping.source}</strong><span>could map to</span><strong>{mapping.target}</strong><span className="muted">{mapping.matchType}{mapping.similarity ? ` · ${(mapping.similarity * 100).toFixed(0)}% name similarity` : ''}</span></div>
                <div className="button-row">
                  <button className="btn btn-primary" disabled={Boolean(saving)} onClick={() => saveMapping(mapping, 'confirm')}>{saving === `confirm:${mapping.source}` ? 'Saving…' : 'Confirm'}</button>
                  <button className="btn btn-secondary" disabled={Boolean(saving)} onClick={() => saveMapping(mapping, 'reject')}>{saving === `reject:${mapping.source}` ? 'Saving…' : 'Reject'}</button>
                </div>
              </div>
            ))}
          </div>
        ) : <p className="muted">No ambiguous name mappings were found.</p>}
      </Card>

      <Card title="Dataset classes and pretrained familiarity">
        <div className="compatibility-class-grid">
          {(data?.classes || []).map((row) => (
            <div className="compatibility-class-card" key={row.name}>
              <div><strong>{row.name}</strong><span>{row.count} image(s)</span></div>
              <StatusBadge
                tone={row.pretrainedFamiliarity?.status === 'exact' ? 'signal' : row.pretrainedFamiliarity?.status === 'lexical_hint' ? 'caution' : 'neutral'}
                label={row.pretrainedFamiliarity?.status === 'exact' ? 'Pretrained vocabulary match' : row.pretrainedFamiliarity?.status === 'lexical_hint' ? 'Vocabulary hint' : 'No vocabulary match'}
                title={row.pretrainedFamiliarity?.matches?.join(', ') || 'No lexical ImageNet match was found.'}
              />
            </div>
          ))}
        </div>
        <p className="muted mt-2">A vocabulary match is only a familiarity hint. It never replaces the dataset label or human verification.</p>
      </Card>
    </PageContainer>
  );
}
