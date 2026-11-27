import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { BarChart, Bar, CartesianGrid, Cell, LineChart, Line, PieChart, Pie, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import MetricCard from '../components/MetricCard.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import ProgressBar from '../components/ProgressBar.jsx';
import ChartCard from '../components/ChartCard.jsx';
import DataTable from '../components/DataTable.jsx';
import LoadingState from '../components/LoadingState.jsx';
import ErrorState from '../components/ErrorState.jsx';
import api from '../services/api.js';

export default function Dashboard() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = () => {
    setLoading(true);
    setError('');
    api.getDashboardSummary()
      .then(setData)
      .catch((err) => setError(err?.response?.data?.detail || err?.message || 'Unable to load dashboard.'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  if (loading) return <PageContainer title="Dashboard" description="Dataset health, review progress, and model performance."><LoadingState label="Loading dashboard…" /></PageContainer>;
  if (error) return <PageContainer title="Dashboard"><ErrorState message={error} onRetry={load} /></PageContainer>;
  if (!data) return <PageContainer title="Dashboard"><ErrorState message="Dashboard returned no data." /></PageContainer>;

  const metrics = [
    ['Total Datasets', data.totalDatasets], ['Total Samples', Number(data.totalSamples || 0).toLocaleString()], ['Noise Rate', Number(data.noiseRate || 0).toFixed(1), '%'], ['Suspicious Samples', Number(data.suspiciousSamples || 0).toLocaleString()],
    ['Pending Reviews', Number(data.pendingReviews || 0).toLocaleString()], ['Reviewed', Number(data.samplesReviewed || 0).toLocaleString()], ['Corrected', Number(data.samplesCorrected || 0).toLocaleString()], ['Correction Yield', Number(data.correctionYield || 0).toFixed(2), '%'],
    ['Current Model', data.currentModelVersion || data.currentModel || '—'], ['Accuracy', (Number(data.accuracy || 0) * 100).toFixed(2), '%'], ['Macro-F1', (Number(data.macroF1 || 0) * 100).toFixed(2), '%'], ['Class Gap', (Number(data.classGap || 0) * 100).toFixed(1), '%'],
  ];
  const outcomeColors = ['#2f6f4e', '#a37a1f', '#b5451b'];
  const reviewTotal = Number(data.samplesReviewed || 0) + Number(data.pendingReviews || 0);

  return <PageContainer title="Dashboard" description="A single view of dataset health, human review, model performance, and adaptive workflow status." actions={<Link className="btn" to={data.activeDatasetId ? `/review-queue?dataset=${data.activeDatasetId}` : "/review-queue"}>Open review queue</Link>}>
    <div className="metric-grid">{metrics.map(([label, value, unit]) => <MetricCard key={label} label={label} value={value} unit={unit} />)}</div>
    <div className="dashboard-grid two-col">
      <ChartCard title="Review outcomes" description="Human-review decisions stored by the platform."><ResponsiveContainer width="100%" height={260}><PieChart><Pie data={data.reviewOutcomes || []} dataKey="value" nameKey="name" outerRadius={90} label>{(data.reviewOutcomes || []).map((e, i) => <Cell key={e.name} fill={outcomeColors[i % outcomeColors.length]} />)}</Pie><Tooltip /></PieChart></ResponsiveContainer></ChartCard>
      <ChartCard title="Model performance" description="Only persisted model results are shown; untrained models are excluded from performance plots."><ResponsiveContainer width="100%" height={260}><BarChart data={data.modelPerformance || []}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="version" /><YAxis domain={[0,1]} tickFormatter={(v) => `${Math.round(v*100)}%`} /><Tooltip formatter={(v) => `${(Number(v)*100).toFixed(2)}%`} /><Bar dataKey="accuracy" name="Accuracy" fill="#2c5f8a" /><Bar dataKey="macroF1" name="Macro-F1" fill="#2f6f4e" /></BarChart></ResponsiveContainer></ChartCard>
      <ChartCard title="Class distribution" description="Samples by task-defined class/subgroup."><ResponsiveContainer width="100%" height={270}><BarChart data={(data.classDistribution || []).map((x) => ({ ...x, className: x.className ?? x.name, count: x.count ?? x.value }))}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="className" angle={-28} textAnchor="end" height={65} /><YAxis /><Tooltip /><Bar dataKey="count" fill="#2c5f8a" /></BarChart></ResponsiveContainer></ChartCard>
      <ChartCard title="Review activity by round" description="Selected, reviewed, and corrected counts."><ResponsiveContainer width="100%" height={270}><LineChart data={data.roundProgress || []}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="round" /><YAxis /><Tooltip /><Line type="monotone" dataKey="selected" stroke="#2c5f8a" strokeWidth={2} /><Line type="monotone" dataKey="reviewed" stroke="#2f6f4e" strokeWidth={2} /><Line type="monotone" dataKey="corrected" stroke="#b5451b" strokeWidth={2} /></LineChart></ResponsiveContainer></ChartCard>
    </div>
    <Card title="Current workflow"><div className="workflow-strip">{['Candidate Detection','Prioritization','Human Review','Label Correction','Retraining','Evaluation','Adaptive Feedback'].map((step, i) => <div className="workflow-step" key={step}><span>{String(i+1).padStart(2,'0')}</span><strong>{step}</strong>{i < 6 && <b>→</b>}</div>)}</div></Card>
    <div className="dashboard-grid two-col">
      <Card title="Recent datasets"><DataTable columns={[{key:'name',label:'Dataset'},{key:'version',label:'Version'},{key:'samples',label:'Samples',render:r=>Number(r.samples || 0).toLocaleString()},{key:'status',label:'Status',render:r=><StatusBadge tone={r.status==='active'?'signal':'info'} label={r.status}/>},{key:'created',label:'Created'}]} rows={data.recentDatasets || []} /></Card>
      <Card title="Recent model runs"><DataTable columns={[{key:'version',label:'Model'},{key:'datasetVersion',label:'Dataset'},{key:'status',label:'Status',render:r=><StatusBadge tone={r.status==='completed'?'signal':'caution'} label={r.status}/>},{key:'accuracy',label:'Accuracy',render:r=>r.status==='completed' ? `${(Number(r.accuracy || 0)*100).toFixed(2)}%` : '—'},{key:'trainingTime',label:'Time',render:r=>Number(r.trainingTime || 0) ? `${r.trainingTime}s` : '—'}]} rows={data.recentModels || []} /></Card>
    </div>
    <Card title="Review progress" actions={<StatusBadge tone="caution" label={data.currentReviewRound || 'No active round'} />}><ProgressBar value={Number(data.samplesReviewed || 0)} max={reviewTotal || 1} label={`${Number(data.samplesReviewed || 0).toLocaleString()} reviewed of ${reviewTotal.toLocaleString()}`} /></Card>
  </PageContainer>;
}
