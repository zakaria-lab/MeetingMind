import React, { useState } from 'react';
import { auth } from '../auth';
import { BrandMark } from '../components/Sidebar';
import { Alert } from '../components/ui/primitives';

type Mode = 'connexion' | 'inscription';

/**
 * Écran de connexion et de création de compte (Supabase Auth, e-mail + mot de passe).
 * Affiché à la place de l'application tant qu'aucune session n'est ouverte.
 */
export const LoginPage: React.FC = () => {
  const [mode, setMode] = useState<Mode>('connexion');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const isSignIn = mode === 'connexion';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    if (!email.trim() || !password) {
      setError('Veuillez renseigner votre e-mail et votre mot de passe.');
      return;
    }
    setLoading(true);
    try {
      if (isSignIn) {
        await auth.signIn(email.trim(), password);
      } else {
        const needsConfirmation = await auth.signUp(email.trim(), password);
        if (needsConfirmation) {
          setInfo('Compte créé : confirmez votre adresse via le lien reçu par e-mail, puis connectez-vous.');
          setMode('connexion');
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur inattendue.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="main" style={{ display: 'grid', placeItems: 'center', minHeight: '100vh' }}>
      <div style={{ width: 'min(420px, 100%)' }} className="stack">
        <div className="sidebar__brand" style={{ justifyContent: 'center', marginBottom: 'var(--sp-4)' }}>
          <BrandMark /> MeetingMind
        </div>
        <form className="card card--pad form" onSubmit={(e) => void handleSubmit(e)} noValidate>
          <div className="stack" style={{ gap: 6 }}>
            <h1 className="page-title" style={{ fontSize: 'var(--fs-xl)' }}>
              {isSignIn ? 'Connexion' : 'Créer un compte'}
            </h1>
            <p className="muted text-sm">Vos comptes rendus restent visibles par vous seul.</p>
          </div>

          <div className="field">
            <label htmlFor="email" className="label">
              Adresse e-mail
            </label>
            <input id="email" type="email" className="input" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} disabled={loading} required />
          </div>
          <div className="field">
            <label htmlFor="password" className="label">
              Mot de passe
            </label>
            <input
              id="password"
              type="password"
              className="input"
              autoComplete={isSignIn ? 'current-password' : 'new-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={loading}
              required
            />
          </div>

          {error && <Alert tone="danger">{error}</Alert>}
          {info && <Alert tone="success">{info}</Alert>}

          <button type="submit" className="btn btn--primary btn--lg btn--block" disabled={loading}>
            {loading ? 'Veuillez patienter…' : isSignIn ? 'Se connecter' : 'Créer le compte'}
          </button>
          <button
            type="button"
            className="link-btn"
            style={{ alignSelf: 'center' }}
            disabled={loading}
            onClick={() => {
              setMode(isSignIn ? 'inscription' : 'connexion');
              setError(null);
              setInfo(null);
            }}
          >
            {isSignIn ? 'Pas encore de compte ? Créer un compte' : 'Déjà un compte ? Se connecter'}
          </button>
        </form>
      </div>
    </main>
  );
};
