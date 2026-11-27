import Card from './Card.jsx';
export default function ChartCard({ title, description, children, actions }) { return <Card title={title} actions={actions}><div className="chart-card-description">{description}</div>{children}</Card>; }
