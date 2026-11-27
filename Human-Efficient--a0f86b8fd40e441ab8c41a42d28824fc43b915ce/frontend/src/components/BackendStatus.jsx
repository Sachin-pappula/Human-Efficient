import { useCallback, useEffect, useState } from 'react';
import api, { getApiErrorMessage } from '../services/api.js';

export default function BackendStatus() {
  const [state, setState] = useState('checking');
  const [detail, setDetail] = useState('Checking backend connection…');

  const check = useCallback(async () => {
    setState('checking');
    try {
      const result = await api.health();
      if (result?.database === 'connected' && result?.schema === 'ready' && result?.storage === 'ready') {
        setState('online');
        setDetail('Backend connected');
      } else {
        setState('degraded');
        const missingTables = Array.isArray(result?.missingTables) && result.missingTables.length
          ? ` Missing tables: ${result.missingTables.join(', ')}.`
          : '';
        const missingColumns = result?.missingColumns && Object.keys(result.missingColumns).length
          ? ` Missing columns: ${Object.entries(result.missingColumns).map(([table, cols]) => `${table}.${cols.join(',')}`).join('; ')}.`
          : '';
        const repairErrors = Array.isArray(result?.schemaRepair?.errors) && result.schemaRepair.errors.length
          ? ` Repair: ${result.schemaRepair.errors[0]}`
          : '';
        setDetail(`Backend is running, but the database schema/storage needs attention.${missingTables}${missingColumns}${repairErrors}`);
      }
    } catch (err) {
      setState('offline');
      setDetail(getApiErrorMessage(err, 'Backend connection failed.'));
    }
  }, []);

  useEffect(() => {
    check();
    const timer = window.setInterval(check, 15000);
    return () => window.clearInterval(timer);
  }, [check]);

  if (state === 'online') {
    return <div className="backend-status backend-status-online" title="FastAPI + database + schema connection is healthy"><span className="backend-status-dot" /> Backend connected</div>;
  }

  return (
    <div className={`backend-status backend-status-${state}`} role="status">
      <span className="backend-status-dot" />
      <span className="backend-status-text">{detail}</span>
      <button type="button" className="btn btn-small btn-secondary" onClick={check} disabled={state === 'checking'}>
        {state === 'checking' ? 'Checking…' : 'Retry'}
      </button>
    </div>
  );
}
