import React, { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { BrandMark, Sidebar } from './components/Sidebar';
import { FeedbackProvider } from './components/ui/feedback';
import { Icon } from './components/ui/Icon';
import { DashboardPage } from './pages/DashboardPage';
import { HistoryPage } from './pages/HistoryPage';
import { ImportPage } from './pages/ImportPage';
import { LoginPage } from './pages/LoginPage';
import { MeetingDetailPage } from './pages/MeetingDetailPage';
import { RecordingPage } from './pages/RecordingPage';
import { RecordPage } from './pages/RecordPage';
import { SettingsPage } from './pages/SettingsPage';
import { TasksPage } from './pages/TasksPage';
import { useAuth } from './useAuth';

/** Mise en page : barre latérale (tiroir sur mobile) et zone principale. */
const Shell: React.FC<{ userEmail: string | null }> = ({ userEmail }) => {
  const [menuOpen, setMenuOpen] = useState<boolean>(false);
  const location = useLocation();

  // Retour en haut de page et fermeture du menu à chaque changement d'écran.
  useEffect(() => {
    window.scrollTo(0, 0);
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setMenuOpen(false);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [menuOpen]);

  return (
    <div className="app-shell">
      <a href="#contenu" className="skip-link">
        Aller au contenu
      </a>
      <header className="topbar">
        <span className="sidebar__brand">
          <BrandMark /> MeetingMind
        </span>
        <button
          className="icon-btn"
          aria-label="Ouvrir le menu"
          aria-expanded={menuOpen}
          aria-controls="sidebar"
          onClick={() => setMenuOpen(true)}
        >
          <Icon name="menu" size={22} />
        </button>
      </header>
      <Sidebar userEmail={userEmail} open={menuOpen} onNavigate={() => setMenuOpen(false)} />
      {menuOpen && <div className="sidebar-backdrop" onClick={() => setMenuOpen(false)} aria-hidden="true" />}
      <main className="main" id="contenu" tabIndex={-1}>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/record" element={<RecordPage />} />
          <Route path="/recordings/:id" element={<RecordingPage />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="/meetings" element={<HistoryPage />} />
          <Route path="/meetings/:id" element={<MeetingDetailPage />} />
          <Route path="/tasks" element={<TasksPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
};

/**
 * Composant racine. Si l'authentification est active, l'écran de connexion
 * remplace l'application tant qu'aucune session n'est ouverte.
 */
export const App: React.FC = () => {
  const { loading, session, allowed } = useAuth();

  if (loading) {
    return (
      <div className="empty" role="status" style={{ minHeight: '100vh', justifyContent: 'center' }}>
        <span className="spinner spinner--lg" />
        <p className="muted">Vérification de la session…</p>
      </div>
    );
  }

  return (
    <FeedbackProvider>
      {allowed ? (
        <BrowserRouter>
          <Shell userEmail={session?.user.email ?? null} />
        </BrowserRouter>
      ) : (
        <LoginPage />
      )}
    </FeedbackProvider>
  );
};

export default App;
