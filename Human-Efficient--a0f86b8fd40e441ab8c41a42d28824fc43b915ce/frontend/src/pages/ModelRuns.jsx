import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import DataTable from '../components/DataTable.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import LoadingState from '../components/LoadingState.jsx';
import api from '../services/api.js';

export default function ModelRuns() {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => { api.getModelRuns().then(setRows).catch((err)=>setError(err?.response?.data?.detail || err?.message || 'Unable to load model runs.')).finally(()=>setLoading(false)); }, []);
  if (loading) return <PageContainer title="Model Runs"><LoadingState label="Loading model runs…" /></PageContainer>;
  if (error) return <PageContainer title="Model Runs"><div className="notice notice-noise">{error}</div></PageContainer>;
  return <PageContainer title="Model Runs" description="Training lineage across dataset versions. A model marked not_trained has no real evaluation metrics yet."><Card><DataTable rows={rows} columns={[{key:'name',label:'Model',render:r=><Link className="link" to={`/models/${r.id}`}>{r.name}</Link>},{key:'datasetVersion',label:'Dataset'},{key:'parent',label:'Parent',render:r=>r.parent||'—'},{key:'status',label:'Status',render:r=><StatusBadge tone={r.status==='completed'?'signal':'caution'} label={r.status}/>},{key:'epochs',label:'Epochs'},{key:'batchSize',label:'Batch'},{key:'learningRate',label:'LR'},{key:'trainingTime',label:'Time',render:r=>`${r.trainingTime}s`},{key:'accuracy',label:'Accuracy',render:r=>r.status==='completed'?`${(r.accuracy*100).toFixed(2)}%`:'—'},{key:'macroF1',label:'Macro-F1',render:r=>r.status==='completed'?(r.macroF1*100).toFixed(2)+'%':'—'}]} /></Card></PageContainer>;
}
