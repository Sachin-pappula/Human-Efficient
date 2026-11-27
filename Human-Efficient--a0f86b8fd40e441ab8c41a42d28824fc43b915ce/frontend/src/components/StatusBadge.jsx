// Tone maps to the semantic color pairs defined in tokens.css.
// 'signal' = clean/kept/correct, 'noise' = suspicious/flagged/disagreed,
// 'caution' = pending/needs attention, 'info' = neutral fact, 'neutral' = default.
const toneClass = {
  signal: 'badge-signal',
  noise: 'badge-noise',
  caution: 'badge-caution',
  info: 'badge-info',
  neutral: 'badge-neutral',
};

export default function StatusBadge({ label, tone = 'neutral', title }) {
  const className = `status-badge ${toneClass[tone] || toneClass.neutral}`;
  return (
    <span className={className} title={title}>
      {label}
    </span>
  );
}
