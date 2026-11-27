export default function EmptyState({
  title = 'Nothing here yet',
  message,
  action,
}) {
  return (
    <div className="state-block state-empty">
      <p className="state-title">{title}</p>
      {message && <p className="state-message">{message}</p>}
      {action && <div className="state-action">{action}</div>}
    </div>
  );
}
