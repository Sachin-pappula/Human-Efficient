import StatusBadge from './StatusBadge.jsx';

// delta: optional { value: '+4.2%', tone: 'signal' | 'noise' | 'caution' | 'info' }
export default function MetricCard({ label, value, unit, delta, footnote }) {
  return (
    <div className="metric-card">
      <span className="metric-card-label">{label}</span>
      <div className="metric-card-value-row">
        <span className="metric-card-value">{value}</span>
        {unit && <span className="metric-card-unit">{unit}</span>}
      </div>
      {(delta || footnote) && (
        <div className="metric-card-footer">
          {delta && <StatusBadge tone={delta.tone || 'neutral'} label={delta.value} />}
          {footnote && <span className="metric-card-footnote">{footnote}</span>}
        </div>
      )}
    </div>
  );
}
