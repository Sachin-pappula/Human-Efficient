export default function LoadingState({ label = 'Loading…' }) {
  return (
    <div className="state-block state-loading" role="status">
      <span className="state-spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
