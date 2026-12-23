/**
 * Utilitaires de dates côté interface.
 * Les dates « AAAA-MM-JJ » sont des jours calendaires locaux : ne jamais passer
 * par toISOString(), qui convertit en UTC et peut donner la veille.
 */

/** Date du jour (fuseau du navigateur) au format AAAA-MM-JJ. */
export function todayLocalISO(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, '0');
  const day = String(now.getDate()).padStart(2, '0');
  return `${now.getFullYear()}-${month}-${day}`;
}

/** Formate une date AAAA-MM-JJ en français (ex. 15/12/2026). */
export function formatDateFr(iso: string | null): string {
  if (!iso) return '';
  const [year, month, day] = iso.slice(0, 10).split('-');
  return `${day}/${month}/${year}`;
}

/** Formate un horodatage ISO en date et heure locales françaises. */
export function formatDateTimeFr(iso: string | null): string {
  if (!iso) return '';
  return new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
}

/** Horodatage en secondes -> « m:ss » ou « h:mm:ss » (ex. 754 -> « 12:34 »). */
export function formatTimestamp(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) return '';
  const total = Math.floor(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, '0');
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}
