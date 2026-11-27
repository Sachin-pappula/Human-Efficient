import { useEffect, useState } from 'react';
import { BarChart, Bar, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import DataTable from '../components/DataTable.jsx';
import LoadingState from '../components/LoadingState.jsx';
import api from '../services/api.js';

export default function ModelComparison() {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    api.getComparisons().then(setRows).catch((err) => setError(err?.response?.data?.detail || err?.message || 'Unable to load model comparisons.')).finally(() => setLoading(false));
  }, []);
  if (loading) return <PageContainer title="Model Comparison"><LoadingState label="Loading model comparison…" /></PageContainer>;
  if (error) return <PageContainer title="Model Comparison"><div className="notice notice-noise">{error}</div></PageContainer>;
  return <PageContainer title="Model Comparison" description="Compare model versions across shared evaluation and review metrics without imposing a ranking beyond the stored values.">
    <Card title="Performance comparison">{rows.length ? <div className="chart-height"><ResponsiveContainer width="100%" height="100%"><BarChart data={rows}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="version"/><YAxis domain={[0,1]} tickFormatter={(v)=>`${Math.round(v*100)}%`}/><Tooltip formatter={(v)=>`${(Number(v)*100).toFixed(2)}%`}/><Bar dataKey="accuracy" name="Accuracy" fill="#2c5f8a"/><Bar dataKey="macroF1" name="Macro-F1" fill="#2f6f4e"/></BarChart></ResponsiveContainer></div> : <div className="muted">No model metrics available.</div>}</Card>
    <Card title="Metric table"><DataTable rows={rows} columns={[{key:'version',label:'Version'},{key:'status',label:'Status'},{key:'datasetVersionId',label:'Dataset version'},{key:'accuracy',label:'Accuracy',render:r=>(r.accuracy*100).toFixed(2)+'%'},{key:'macroF1',label:'Macro-F1',render:r=>(r.macroF1*100).toFixed(2)+'%'},{key:'classGap',label:'Class gap',render:r=>(r.classGap*100).toFixed(1)+'%'},{key:'reviewEffort',label:'Review effort',render:r=>Number(r.reviewEffort||0).toLocaleString()}]}/></Card>
  </PageContainer>;
}
