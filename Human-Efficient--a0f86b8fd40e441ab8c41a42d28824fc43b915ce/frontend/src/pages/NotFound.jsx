import { Link } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import EmptyState from '../components/EmptyState.jsx';

export default function NotFound() {
  return (
    <PageContainer title="Page not found">
      <EmptyState
        title="Nothing at this address"
        message="The page you're looking for doesn't exist."
        action={<Link to="/dashboard" className="btn">Back to dashboard</Link>}
      />
    </PageContainer>
  );
}
