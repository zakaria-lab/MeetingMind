import React from 'react';
import { NavLink } from 'react-router-dom';
import { AUTH_ENABLED, auth } from '../auth';
import { ThemeChoice, useTheme } from '../theme';
import { Icon, IconName } from './ui/Icon';

interface NavEntry {
  to: string;
  label: string;
  icon: IconName;
  end?: boolean;
}

const MAIN_NAV: NavEntry[] = [
  { to: '/', label: 'Tableau de bord', icon: 'dashboard', end: true },
  { to: '/record', label: 'Enregistrer', icon: 'mic' },
  { to: '/import', label: 'Importer', icon: 'upload' },
];

const WORK_NAV: NavEntry[] = [
  { to: '/meetings', label: 'Réunions', icon: 'file' },
  { to: '/tasks', label: 'Tâches', icon: 'tasks' },
  { to: '/settings', label: 'Paramètres', icon: 'settings' },
];

const THEMES: { value: ThemeChoice; label: string; icon: IconName }[] = [
  { value: 'light', label: 'Thème clair', icon: 'sun' },
  { value: 'system', label: 'Thème du système', icon: 'monitor' },
  { value: 'dark', label: 'Thème sombre', icon: 'moon' },
];

/** Logo : une onde sonore stylisée (marque propre au projet). */
export const BrandMark: React.FC = () => (
  <span className="brand-mark" aria-hidden="true">
    <Icon name="wave" size={18} strokeWidth={2.25} />
  </span>
);

interface SidebarProps {
  userEmail: string | null;
  open: boolean;
  onNavigate: () => void;
}

/** Barre latérale : navigation principale, bascule de thème, session. */
export const Sidebar: React.FC<SidebarProps> = ({ userEmail, open, onNavigate }) => {
  const [theme, setTheme] = useTheme();

  const renderLink = (entry: NavEntry) => (
    <NavLink
      key={entry.to}
      to={entry.to}
      end={entry.end}
      className={({ isActive }) => (isActive ? 'nav-item active' : 'nav-item')}
      onClick={onNavigate}
    >
      <Icon name={entry.icon} size={18} />
      {entry.label}
    </NavLink>
  );

  return (
    <aside className={`sidebar ${open ? 'is-open' : ''}`} id="sidebar" aria-label="Navigation principale">
      <NavLink to="/" className="sidebar__brand" onClick={onNavigate}>
        <BrandMark />
        MeetingMind
      </NavLink>

      <NavLink to="/record" className="btn btn--primary sidebar__cta" onClick={onNavigate}>
        <Icon name="mic" size={16} strokeWidth={2} /> Nouvel enregistrement
      </NavLink>

      <nav className="sidebar__nav">
        {MAIN_NAV.map(renderLink)}
        <p className="sidebar__section-title">Suivi</p>
        {WORK_NAV.map(renderLink)}
      </nav>

      <div className="sidebar__footer">
        <div className="segmented" role="radiogroup" aria-label="Thème de l'interface">
          {THEMES.map((option) => (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={theme === option.value}
              aria-label={option.label}
              title={option.label}
              onClick={() => setTheme(option.value)}
            >
              <Icon name={option.icon} size={16} />
            </button>
          ))}
        </div>
        {AUTH_ENABLED && (
          <>
            {userEmail && (
              <p className="sidebar__user" title={userEmail}>
                {userEmail}
              </p>
            )}
            <button type="button" className="nav-item" style={{ border: 0, background: 'none' }} onClick={() => void auth.signOut()}>
              <Icon name="logout" size={18} /> Se déconnecter
            </button>
          </>
        )}
      </div>
    </aside>
  );
};
