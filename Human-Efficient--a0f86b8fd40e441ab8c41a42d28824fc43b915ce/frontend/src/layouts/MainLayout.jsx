import { Outlet } from 'react-router-dom';
import Sidebar from '../components/Sidebar.jsx';
import Topbar from '../components/Topbar.jsx';
import BackendStatus from '../components/BackendStatus.jsx';
import '../styles/shell.css';

export default function MainLayout() {
  return (
    <div className="app-shell">
      <Sidebar />
      <div className="app-main">
        <Topbar />
        <BackendStatus />
        <main className="app-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
