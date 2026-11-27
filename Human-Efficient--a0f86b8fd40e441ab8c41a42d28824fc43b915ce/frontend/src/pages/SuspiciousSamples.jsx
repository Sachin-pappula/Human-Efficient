import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import DataTable from '../components/DataTable.jsx';
import FilterBar from '../components/FilterBar.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import LoadingState from '../components/LoadingState.jsx';
import ErrorState from '../components/ErrorState.jsx';
import EmptyState from '../components/EmptyState.jsx';
import api from '../services/api.js';
import { apiAssetUrl } from '../utils/urls.js';


export default function SuspiciousSamples() {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [priority, setPriority] = useState('all');
  const [subgroup, setSubgroup] = useState('all');
  const [searchParams] = useSearchParams();
  const datasetId = searchParams.get('dataset');

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    setError('');
    api.getSamples(datasetId ? { dataset_id: datasetId } : undefined)
      .then((result) => mounted && setRows(result))
      .catch((err) => mounted && setError(err?.response?.data?.detail || err?.message || 'Unable to load suspicious samples.'))
      .finally(() => mounted && setLoading(false));
    return () => { mounted = false; };
  }, [datasetId]);

  const classOptions = useMemo(() => Array.from(new Set(rows.map((r) => r.subgroup).filter(Boolean))).sort().map((x) => ({ value: x, label: x })), [rows]);
  const filtered = rows.filter((r) =>
    (!search || `${r.id} ${r.currentLabel}`.toLowerCase().includes(search.toLowerCase())) &&
    (status === 'all' || r.reviewStatus === status) &&
    (priority === 'all' || r.priority === priority) &&
    (subgroup === 'all' || r.subgroup === subgroup)
  );

  if (loading) return <PageContainer title="Suspicious Samples"><LoadingState label="Loading suspicious samples…" /></PageContainer>;
  if (error) return <PageContainer title="Suspicious Samples"><ErrorState message={error} /></PageContainer>;
  const activeDatasetId = rows[0]?.datasetId || datasetId || '';

  if (!rows.length) return <PageContainer title="Suspicious Samples"><Card title="Candidate samples"><EmptyState title="No candidates yet" description="Import model evidence and run candidate scoring for this dataset before samples appear here." /></Card></PageContainer>;

  const humanReviewCount = rows.filter((r) => r.decisionBand === 'human_review' && r.reviewStatus === 'pending').length;
  const monitorCount = rows.filter((r) => r.decisionBand === 'monitor').length;
  const autoCorrectedCount = rows.filter((r) => r.reviewStatus === 'auto_corrected').length;

  return <PageContainer title="Suspicious Samples" description="Ranked candidates from the current trained dataset only. Only unresolved HUMAN_REVIEW samples enter the human Review Queue.">
    {activeDatasetId ? <div className="notice notice-info mb-2"><strong>Active dataset:</strong> <span className="mono">{activeDatasetId}</span></div> : null}
    <div className="metric-grid compact">
      <div className="metric-card"><span>Human review</span><strong>{humanReviewCount}</strong><small>Pending HITL</small></div>
      <div className="metric-card"><span>Monitor</span><strong>{monitorCount}</strong><small>No human review yet</small></div>
      <div className="metric-card"><span>Auto corrected</span><strong>{autoCorrectedCount}</strong><small>Re-check confirmed</small></div>
    </div>
    <Card><FilterBar search={search} onSearch={setSearch} filters={[
      {name:'status',label:'Review state',value:status,onChange:setStatus,options:[{value:'all',label:'All'},{value:'pending',label:'Human review pending'},{value:'not_selected',label:'High-risk, not selected'},{value:'monitor',label:'Monitor — no human review'},{value:'not_required',label:'Not required'},{value:'auto_corrected',label:'Auto corrected'},{value:'corrected',label:'Human corrected'},{value:'kept',label:'Human kept'},{value:'disagreed',label:'Disagreed'}]},
      {name:'priority',label:'Priority',value:priority,onChange:setPriority,options:[{value:'HIGH',label:'High'},{value:'MEDIUM',label:'Medium'},{value:'LOW',label:'Low'}]},
      {name:'subgroup',label:'Class',value:subgroup,onChange:setSubgroup,options:classOptions}
    ]}/><DataTable rows={filtered} columns={[
      {key:'rank',label:'Rank',render:r=><span className="mono">{r.rank}</span>},
      {key:'image',label:'Image',render:r=>r.imageUrl ? <img className="table-thumb" src={apiAssetUrl(r.imageUrl)} alt={r.currentLabel || 'Sample'} /> : <span className="sample-preview-placeholder small">{(r.currentLabel || '?').slice(0,1).toUpperCase()}</span>},
      {key:'id',label:'Sample',render:r=><Link className="link mono" to={`/samples/${r.id}`}>{r.id}</Link>},
      {key:'currentLabel',label:'Current'}, {key:'predictedLabel',label:'Predicted'},
      {key:'decisionBand',label:'Decision',render:r=><StatusBadge tone={r.decisionBand==='auto_correct_candidate'?'noise':r.decisionBand==='human_review'?'caution':'info'} label={String(r.decisionBand || 'monitor').replaceAll('_',' ')} />},
      {key:'confidence',label:'Confidence',render:r=>Number(r.confidence||0).toFixed(3)},
      {key:'loss',label:'Loss',render:r=>Number(r.loss||0).toFixed(3)},
      {key:'uncertainty',label:'Uncertainty',render:r=>Number(r.uncertainty||0).toFixed(3)},
      {key:'suspicionScore',label:'Suspicion',render:r=>Number(r.suspicionScore||0).toFixed(3)},
      {key:'influenceScore',label:'Influence',render:r=>Number(r.influenceScore||0).toFixed(3)},
      {key:'diversityScore',label:'Diversity',render:r=>Number(r.diversityScore||0).toFixed(3)},
      {key:'priority',label:'Priority',render:r=><StatusBadge tone={r.priority==='HIGH'?'noise':r.priority==='MEDIUM'?'caution':'info'} label={r.priority}/>},
      {key:'reviewStatus',label:'Review',render:r=>{const labels={pending:'Human review pending',not_selected:'High-risk, not selected',monitor:'Monitor — no human review',not_required:'Not required',auto_corrected:'Auto corrected',corrected:'Human corrected',kept:'Human kept',disagreed:'Disagreed'}; const tone=r.reviewStatus==='auto_corrected'||r.reviewStatus==='corrected'?'signal':r.reviewStatus==='disagreed'?'noise':r.reviewStatus==='pending'?'caution':'info'; return <StatusBadge tone={tone} label={labels[r.reviewStatus]||r.reviewStatus||'Not required'}/>;}}]} rows={filtered}/></Card>
  </PageContainer>;
}
