import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App.jsx';
import './styles/global.css';
import './styles/app.css';
import './styles/backend-status.css';
import { ReviewProvider } from './context/ReviewContext.jsx';
import ErrorBoundary from './components/ErrorBoundary.jsx';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <ReviewProvider>
        <ErrorBoundary>
          <App />
        </ErrorBoundary>
      </ReviewProvider>
    </BrowserRouter>
  </React.StrictMode>
);
