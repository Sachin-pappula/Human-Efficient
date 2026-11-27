import { NavLink } from 'react-router-dom';
import Icon from './Icon.jsx';
import { navSections } from '../utils/navConfig.js';

export default function Sidebar() {
  return (
    <aside className="sidebar">
      <div className="sidebar-brand">
        <span className="sidebar-brand-mark" aria-hidden="true" />
        <div className="sidebar-brand-text">
          <span className="sidebar-brand-title">Noisy Data</span>
          <span className="sidebar-brand-subtitle">Cleaning Platform</span>
        </div>
      </div>

      <nav className="sidebar-nav" aria-label="Main">
        {navSections.map((section, index) => (
          <div className="sidebar-section" key={section.label ?? `section-${index}`}>
            {section.label && (
              <div className="sidebar-section-label">{section.label}</div>
            )}
            <ul>
              {section.items.map((item) => (
                <li key={item.path}>
                  <NavLink
                    to={item.path}
                    title={item.label}
                    className={({ isActive }) =>
                      isActive ? 'sidebar-link sidebar-link-active' : 'sidebar-link'
                    }
                  >
                    <Icon name={item.icon} />
                    <span>{item.label}</span>
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
    </aside>
  );
}
