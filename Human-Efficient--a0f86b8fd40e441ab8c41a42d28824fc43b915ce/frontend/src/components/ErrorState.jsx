export default function ErrorState({
  title = "This didn't load",
  message = 'Something went wrong while fetching this data.',
  onRetry,
}) {
  return (
    <div className="state-block state-error" role="alert">
      <span className="state-icon" aria-hidden="true">
        !
      </span>
      <div>
        <p className="state-title">{title}</p>
        <p className="state-message">{message}</p>
        {onRetry && (
          <button type="button" className="btn btn-secondary" onClick={onRetry}>
            Try again
          </button>
        )}
      </div>
    </div>
  );
}
