export default function ReviewDecisionButtons({
  onDecision,
  disabled = false,
  selectedDecision = null,
  savingDecision = null,
}) {
  const button = (decision, className) => (
    <button
      type="button"
      disabled={disabled || Boolean(savingDecision)}
      className={`btn ${className} review-decision-btn ${selectedDecision === decision ? 'is-selected' : ''}`}
      aria-pressed={selectedDecision === decision}
      onClick={() => onDecision(decision)}
    >
      {savingDecision === decision ? 'Saving…' : decision}
    </button>
  );

  return (
    <div className="review-actions" role="group" aria-label="Review decision">
      {button('KEEP', 'btn-signal')}
      {button('CORRECT', 'btn-primary')}
      {button('DISAGREE', 'btn-noise')}
    </div>
  );
}
