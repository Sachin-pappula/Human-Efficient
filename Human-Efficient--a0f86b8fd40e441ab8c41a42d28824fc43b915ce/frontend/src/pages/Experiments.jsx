import { useEffect, useState } from 'react';
import { BarChart, Bar, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import DataTable from '../components/DataTable.jsx';
import FilterBar from '../components/FilterBar.jsx';
import api from '../services/api.js';

const n = (value) => Number.isFinite(Number(value)) ? Number(value) : 0;

export default function Experiments() {
  const [rows, setRows] = useState([]);
  const [method, setMethod] = useState('all');

  useEffect(() => {
    api.getExperiments().then(setRows).catch(() => setRows([]));
  }, []);

  const methods = Array.from(new Set(rows.map((row) => row.method).filter(Boolean)))
    .map((value) => ({ value, label: value }));
  const filtered = rows.filter((row) => method === 'all' || row.method === method);

  return (
    <PageContainer title="Experiments" description="Research baselines and adaptive-selection experiments with comparable review budgets.">
      <Card>
        <FilterBar
          filters={[{
            name: 'method',
            label: 'Method',
            value: method,
            onChange: setMethod,
            options: methods,
          }]}
        />
        {!rows.length ? (
          <p className="muted">No persisted experiment results are available yet.</p>
        ) : (
          <DataTable rows={filtered} columns={[
            { key: 'method', label: 'Method' },
            { key: 'k', label: 'K', render: (r) => n(r.k).toLocaleString() },
            { key: 'precision', label: 'Precision@K', render: (r) => n(r.precision).toFixed(4) },
            { key: 'recall', label: 'Recall@K', render: (r) => n(r.recall).toFixed(4) },
            { key: 'noisyFound', label: 'Noisy found', render: (r) => n(r.noisyFound).toLocaleString() },
            { key: 'accuracy', label: 'Accuracy', render: (r) => `${(n(r.accuracy) * 100).toFixed(2)}%` },
            { key: 'macroF1', label: 'Macro-F1', render: (r) => `${(n(r.macroF1) * 100).toFixed(2)}%` },
            { key: 'classGap', label: 'Class gap', render: (r) => `${(n(r.classGap) * 100).toFixed(1)}%` },
            { key: 'computeTime', label: 'Compute', render: (r) => `${n(r.computeTime).toFixed(1)}s` },
          ]} />
        )}
      </Card>
      <Card title="Precision@K comparison">
        <div className="chart-height">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={filtered}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="method" angle={-25} textAnchor="end" height={70} />
              <YAxis domain={[0, 1]} tickFormatter={(v) => n(v).toFixed(1)} />
              <Tooltip formatter={(v) => n(v).toFixed(4)} />
              <Bar dataKey="precision" fill="#2c5f8a" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Card>
    </PageContainer>
  );
}
