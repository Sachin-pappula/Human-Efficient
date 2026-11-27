import PageContainer from './PageContainer.jsx';
import EmptyState from './EmptyState.jsx';

// Used only by pages that haven't been built out yet. Each page that
// uses this gets replaced with real content in its own stage — once a
// page is built, it stops importing this component entirely.
export default function ComingSoon({ title, description, builtIn }) {
  return (
    <PageContainer title={title} description={description}>
      <EmptyState
        title="Not built yet"
        message={builtIn ? `This page is built out in ${builtIn}.` : undefined}
      />
    </PageContainer>
  );
}
