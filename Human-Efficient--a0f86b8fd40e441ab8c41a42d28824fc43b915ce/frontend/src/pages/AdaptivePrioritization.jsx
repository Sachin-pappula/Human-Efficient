import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import DataTable from '../components/DataTable.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import EmptyState from '../components/EmptyState.jsx';
import LoadingState from '../components/LoadingState.jsx';
import api from '../services/api.js';

export default function AdaptivePrioritization(){
  const [params] = useSearchParams();
  const datasetId = params.get('dataset');
  const [rows,setRows]=useState([]);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState('');
  useEffect(()=>{
    setLoading(true); setError('');
    api.getAdaptiveSelections(datasetId).then(setRows).catch((err)=>setError(err?.response?.data?.detail||err?.message||'Unable to load adaptive selections.')).finally(()=>setLoading(false));
  },[datasetId]);
  const current = rows[0];
  const round = current?.reviewRound || '—';
  const selectedCount = current?.selectedCount ?? rows.length;
  const datasetVersion = current?.datasetVersion || '—';
  const candidatePool = current?.candidatePoolCount ?? Math.max(selectedCount * 2, selectedCount);
  const components=[['Loss','Strong candidate detector'],['Confidence','Prediction certainty signal'],['Uncertainty','Ambiguity signal'],['Suspicion','Combined candidate evidence'],['Influence','Impact on predictions'],['Diversity','Coverage / redundancy control'],['Subgroup','Soft class-aware coverage'],['Feedback','Prior-round review information']];
  const summary = useMemo(()=>({candidatePool, selected:selectedCount, reviewed:current?.reviewedCount||0, status:current?.status||'not_started'}),[candidatePool,selectedCount,current]);
  if(loading)return <PageContainer title="Adaptive Prioritization"><LoadingState label="Loading adaptive selections…"/></PageContainer>;
  if(error)return <PageContainer title="Adaptive Prioritization"><div className="notice notice-noise">{error}</div></PageContainer>;
  return <PageContainer title="Adaptive Prioritization" description="Two-stage selection: strong candidate detection first, then re-ranking with complementary coverage and feedback signals.">
    <Card title="Selection architecture"><div className="workflow-vertical">{['Candidate detector','Candidate pool','Influence + diversity + subgroup re-ranking','Human review','Feedback from reviewed samples','Next round'].map((x,i)=><div key={x} className="workflow-vertical-item"><span>{i+1}</span><strong>{x}</strong>{i<5&&<b>↓</b>}</div>)}</div></Card>
    <div className="content-grid two-col">
      <Card title="Scoring components"><div className="component-list">{components.map(([name,desc])=><div key={name}><StatusBadge tone={name==='Loss'||name==='Suspicion'?'noise':'info'} label={name}/><span>{desc}</span></div>)}</div></Card>
      <Card title="Current round"><div className="detail-list"><div><dt>Round</dt><dd>{round}</dd></div><div><dt>Dataset version</dt><dd>{datasetVersion}</dd></div><div><dt>Candidate pool</dt><dd>{summary.candidatePool.toLocaleString()}</dd></div><div><dt>Review budget / selected</dt><dd>{summary.selected.toLocaleString()}</dd></div><div><dt>Reviewed</dt><dd>{summary.reviewed.toLocaleString()}</dd></div><div><dt>Soft subgroup constraint</dt><dd>Enabled</dd></div><div><dt>Feedback</dt><dd>{current ? 'Enabled' : 'Waiting for first round'}</dd></div><div><dt>Status</dt><dd>{summary.status}</dd></div></div></Card>
    </div>
    {!rows.length ? <Card title="Adaptive selections"><EmptyState title="No adaptive selection yet" description="Import the real Colab evidence artifacts on a dataset details page, then run adaptive prioritization."/></Card> : <Card title="Selected samples"><DataTable rows={rows} columns={[{key:'selectionRank',label:'Rank',render:r=><span className="mono">#{r.selectionRank}</span>},{key:'sampleId',label:'Sample'},{key:'score',label:'Score',render:r=>Number(r.score||0).toFixed(3)},{key:'influenceComponent',label:'Influence',render:r=>Number(r.influenceComponent||0).toFixed(3)},{key:'diversityComponent',label:'Diversity',render:r=>Number(r.diversityComponent||0).toFixed(3)},{key:'subgroupComponent',label:'Subgroup',render:r=>Number(r.subgroupComponent||0).toFixed(3)},{key:'feedbackComponent',label:'Feedback',render:r=>Number(r.feedbackComponent||0).toFixed(3)},{key:'selectionReason',label:'Selection reason'}]}/></Card>}
  </PageContainer>;
}
