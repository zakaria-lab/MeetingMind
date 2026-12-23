import { useEffect, useState } from 'react';
import type { Session } from '@supabase/supabase-js';
import { AUTH_ENABLED, auth } from './auth';

export interface AuthState {
  /** true tant que la session initiale n'est pas connue. */
  loading: boolean;
  /** Session active, ou null (non connecté, ou mode local). */
  session: Session | null;
  /** true si l'utilisateur peut accéder à l'application. */
  allowed: boolean;
}

/**
 * Suit la session Supabase. En mode local (VITE_AUTH_ENABLED=false),
 * l'accès est toujours autorisé.
 */
export function useAuth(): AuthState {
  const [loading, setLoading] = useState<boolean>(AUTH_ENABLED);
  const [session, setSession] = useState<Session | null>(null);

  useEffect(() => {
    if (!AUTH_ENABLED) return undefined;
    let active = true;
    auth
      .getSession()
      .then((current) => {
        if (active) setSession(current);
      })
      .catch(() => {
        if (active) setSession(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    const unsubscribe = auth.onSessionChange((next) => setSession(next));
    return () => {
      active = false;
      unsubscribe();
    };
  }, []);

  return { loading, session, allowed: !AUTH_ENABLED || session !== null };
}
