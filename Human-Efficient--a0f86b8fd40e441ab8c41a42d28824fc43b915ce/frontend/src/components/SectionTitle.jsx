export default function SectionTitle({ title, description, action }) {
  return <div className="section-title-row"><div><h2 className="section-title">{title}</h2>{description && <p className="section-description">{description}</p>}</div>{action && <div>{action}</div>}</div>;
}
