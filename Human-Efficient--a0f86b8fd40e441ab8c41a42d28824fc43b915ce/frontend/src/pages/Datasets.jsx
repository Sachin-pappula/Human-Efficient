import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import FilterBar from '../components/FilterBar.jsx';
import DataTable from '../components/DataTable.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import LoadingState from '../components/LoadingState.jsx';
import ErrorState from '../components/ErrorState.jsx';
import EmptyState from '../components/EmptyState.jsx';
import api from '../services/api.js';

export default function Datasets() {
  const [rows, setRows] = useState([]);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = () => {
    setLoading(true);
    setError('');
    api.getDatasets()
      .then(setRows)
      .catch((err) => setError(err?.response?.data?.detail || err?.message || 'Unable to load datasets.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const filtered = rows.filter((d) => (!search || String(d.name || '').toLowerCase().includes(search.toLowerCase())) && (status === 'all' || d.status === status));

  if (loading) return <PageContainer title="Datasets"><LoadingState label="Loading datasets…" /></PageContainer>;
  if (error) return <PageContainer title="Datasets"><ErrorState message={error} /></PageContainer>;

  return <PageContainer title="Datasets" description="Manage datasets, versions, validation status, and the active ML workflow." actions={<Link className="btn" to="/datasets/upload">Upload dataset</Link>}>
    {!rows.length ? <Card title="Datasets"><EmptyState title="No datasets yet" message="Upload an image dataset to start the workflow." action={<Link className="btn" to="/datasets/upload">Upload dataset</Link>} /></Card> : <Card><FilterBar search={search} onSearch={setSearch} filters={[{name:'status',label:'Status',value:status,onChange:setStatus,options:[{value:'active',label:'Active'},{value:'ready',label:'Ready'},{value:'reviewed',label:'Reviewed'}]}]}/><DataTable rows={filtered} columns={[{key:'name',label:'Dataset',render:r=><Link className="link" to={`/datasets/${r.id}`}>{r.name}</Link>},{key:'version',label:'Version',render:r=><span className="mono">{r.version}</span>},{key:'samples',label:'Samples',render:r=>Number(r.samples || 0).toLocaleString()},{key:'classes',label:'Classes'},{key:'noiseRate',label:'Noise',render:r=>r.noiseEstimated ? `${Number(r.noiseRate || 0).toFixed(1)}%` : 'Not estimated'},{key:'status',label:'Status',render:r=><StatusBadge tone={r.status==='active'?'signal':r.status==='reviewed'?'caution':'info'} label={r.status}/>},{key:'model',label:'Model'},{key:'created',label:'Created'}]} rows={filtered}/></Card>}
  </PageContainer>;
}
