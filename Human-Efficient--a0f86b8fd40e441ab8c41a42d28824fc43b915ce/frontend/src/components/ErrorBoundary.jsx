import React from 'react';
import Card from './Card.jsx';
import PageContainer from './PageContainer.jsx';

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, message: error?.message || 'Unexpected application error.' };
  }

  componentDidCatch(error, info) {
    // Keep production UI resilient while leaving details available in the browser console.
    console.error('UI error boundary caught an error:', error, info);
  }

  handleReload = () => {
    window.location.reload();
  };

  render() {
    if (!this.state.hasError) return this.props.children;

    return (
      <PageContainer title="Application error" description="The page could not be rendered safely.">
        <Card title="Something went wrong">
          <p className="muted">{this.state.message}</p>
          <button className="btn mt-2" type="button" onClick={this.handleReload}>
            Reload application
          </button>
        </Card>
      </PageContainer>
    );
  }
}
