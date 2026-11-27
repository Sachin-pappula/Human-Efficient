import { Link, useLocation } from 'react-router-dom';
import { routeLabels } from '../utils/navConfig.js';

// Falls back to a readable version of the path segment when it isn't a
// known nav route (e.g. a dynamic :id segment like /samples/482).
function labelFor(segment, fullPath) {
  if (routeLabels[fullPath]) return routeLabels[fullPath];
  if (/^\d+$/.test(segment) || segment.length > 12) return 'Details';
  return segment
    .split('-')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ');
}

export default function Breadcrumbs() {
  const { pathname } = useLocation();
  const segments = pathname.split('/').filter(Boolean);

  if (segments.length === 0) return null;

  const crumbs = segments.map((segment, index) => {
    const fullPath = '/' + segments.slice(0, index + 1).join('/');
    return { path: fullPath, label: labelFor(segment, fullPath) };
  });

  return (
    <nav className="breadcrumbs" aria-label="Breadcrumb">
      <ol>
        <li>
          <Link to="/dashboard">Home</Link>
        </li>
        {crumbs.map((crumb, index) => (
          <li key={crumb.path} aria-current={index === crumbs.length - 1 ? 'page' : undefined}>
            <span className="breadcrumb-separator">/</span>
            {index === crumbs.length - 1 ? (
              <span>{crumb.label}</span>
            ) : (
              <Link to={crumb.path}>{crumb.label}</Link>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}
