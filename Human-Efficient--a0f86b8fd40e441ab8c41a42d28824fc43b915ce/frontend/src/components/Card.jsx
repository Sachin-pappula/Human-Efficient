export default function Card({ title, actions, children, className = '', padded = true }) {
  return (
    <section className={`card ${padded ? 'card-padded' : ''} ${className}`}>
      {(title || actions) && (
        <div className="card-header">
          {title && <h3 className="card-title">{title}</h3>}
          {actions && <div className="card-actions">{actions}</div>}
        </div>
      )}
      <div className="card-body">{children}</div>
    </section>
  );
}
