import Breadcrumbs from './Breadcrumbs.jsx';
import StatusBadge from './StatusBadge.jsx';
import { USE_MOCK_DATA } from '../utils/config.js';

export default function Topbar() {
  return (
    <header className="topbar">
      <Breadcrumbs />
      <div className="topbar-right">
        {USE_MOCK_DATA && (
          <StatusBadge tone="caution" label="Mock data" title="Not yet connected to the FastAPI backend" />
        )}
      </div>
    </header>
  );
}
