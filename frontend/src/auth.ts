/**
 * Authentification via Supabase Auth (point d'accès unique, comme api.ts pour l'API).
 *
 * - VITE_AUTH_ENABLED=false : mode local, aucune connexion demandée.
 * - VITE_AUTH_ENABLED=true : connexion par e-mail et mot de passe ; le jeton
 *   d'accès est joint à chaque appel de l'API par api.ts.
 *
 * Seule la clé publiable (publishable / anon) est utilisée ici, jamais la clé
 * secrète (service_role).
 */
import { createClient, type Session, type SupabaseClient } from '@supabase/supabase-js';

export const AUTH_ENABLED = import.meta.env.VITE_AUTH_ENABLED === 'true';

let client: SupabaseClient | null = null;

/** Retourne le client Supabase (créé à la première utilisation). */
function getClient(): SupabaseClient {
  if (!client) {
    const url = import.meta.env.VITE_SUPABASE_URL;
    const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;
    if (!url || !key) {
      throw new Error(
        'Configuration manquante : VITE_SUPABASE_URL et VITE_SUPABASE_PUBLISHABLE_KEY sont requis.',
      );
    }
    client = createClient(url, key);
  }
  return client;
}

/** Traduit les erreurs courantes de Supabase Auth en messages français. */
function translateError(message: string): string {
  const lower = message.toLowerCase();
  if (lower.includes('invalid login credentials')) return 'E-mail ou mot de passe incorrect.';
  if (lower.includes('email not confirmed')) return "Adresse e-mail non confirmée : vérifiez votre boîte de réception.";
  if (lower.includes('already registered')) return 'Un compte existe déjà avec cette adresse.';
  if (lower.includes('password')) return 'Mot de passe refusé (au moins 6 caractères).';
  return message;
}

export const auth = {
  /** Session courante (rafraîchie si nécessaire), ou null. */
  async getSession(): Promise<Session | null> {
    if (!AUTH_ENABLED) return null;
    const { data } = await getClient().auth.getSession();
    return data.session;
  },

  /** Jeton d'accès à joindre aux appels de l'API, ou null. */
  async getAccessToken(): Promise<string | null> {
    const session = await auth.getSession();
    return session ? session.access_token : null;
  },

  /** Connexion par e-mail et mot de passe. */
  async signIn(email: string, password: string): Promise<void> {
    const { error } = await getClient().auth.signInWithPassword({ email, password });
    if (error) throw new Error(translateError(error.message));
  },

  /**
   * Création de compte. Retourne true si une confirmation par e-mail est
   * nécessaire avant de pouvoir se connecter.
   */
  async signUp(email: string, password: string): Promise<boolean> {
    const { data, error } = await getClient().auth.signUp({ email, password });
    if (error) throw new Error(translateError(error.message));
    return data.session === null;
  },

  /** Déconnexion de cet appareil uniquement. */
  async signOut(): Promise<void> {
    if (!AUTH_ENABLED) return;
    await getClient().auth.signOut({ scope: 'local' });
  },

  /** S'abonne aux changements de session ; retourne la fonction de désabonnement. */
  onSessionChange(callback: (session: Session | null) => void): () => void {
    if (!AUTH_ENABLED) return () => undefined;
    const { data } = getClient().auth.onAuthStateChange((_event, session) => callback(session));
    return () => data.subscription.unsubscribe();
  },
};
