import React from 'react';
import { ApiError, MeetingStatus, TaskStatus } from '../../api';
import { formatTimestamp } from '../../dates';
import { Icon, IconName } from './Icon';

/** Message d'erreur lisible (message de l'API, sinon texte de repli). */
export function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

/* --- En-tête de page --- */

export const PageHeader: React.FC<{
  title: React.ReactNode;
  lead?: React.ReactNode;
  eyebrow?: React.ReactNode;
  actions?: React.ReactNode;
}> = ({ title, lead, eyebrow, actions }) => (
  <header className="page-header">
    <div className="page-header__text">
      {eyebrow && <div className="page-eyebrow">{eyebrow}</div>}
      <h1 className="page-title">{title}</h1>
      {lead && <p className="page-lead">{lead}</p>}
    </div>
    {actions && <div className="page-header__actions">{actions}</div>}
  </header>
);

/* --- Carte avec en-tête --- */

export const Card: React.FC<{
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  icon?: IconName;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyless?: boolean;
  id?: string;
}> = ({ title, subtitle, icon, actions, children, className, bodyless, id }) => (
  <section className={`card ${className ?? ''}`} id={id} aria-labelledby={title && id ? `${id}-title` : undefined}>
    {(title || actions) && (
      <div className="card__header">
        <div>
          {title && (
            <h2 className="card__title" id={id ? `${id}-title` : undefined}>
              {icon && <Icon name={icon} size={18} />}
              {title}
            </h2>
          )}
          {subtitle && <p className="card__subtitle">{subtitle}</p>}
        </div>
        {actions && <div className="row">{actions}</div>}
      </div>
    )}
    {bodyless ? children : <div className="card__body">{children}</div>}
  </section>
);

/* --- Badges d'état --- */

type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger';

export const Badge: React.FC<{ tone?: BadgeTone; icon?: IconName; dot?: boolean; title?: string; children: React.ReactNode }> = ({
  tone = 'neutral',
  icon,
  dot,
  title,
  children,
}) => (
  <span className={`badge ${tone === 'neutral' ? '' : `badge--${tone}`}`} title={title}>
    {dot && <span className="badge__dot" aria-hidden="true" />}
    {icon && <Icon name={icon} size={13} strokeWidth={2} />}
    {children}
  </span>
);

export const MeetingStatusBadge: React.FC<{ statut: MeetingStatus }> = ({ statut }) =>
  statut === 'valide' ? (
    <Badge tone="success" dot>
      Validé
    </Badge>
  ) : (
    <Badge dot>Brouillon</Badge>
  );

export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  a_faire: 'À faire',
  en_cours: 'En cours',
  terminee: 'Terminée',
};

export const VerifyBadge: React.FC<{ reason?: string | null }> = ({ reason }) => (
  <Badge tone="warning" icon="alert" title={reason ?? undefined}>
    À vérifier
  </Badge>
);

export const OverdueBadge: React.FC = () => (
  <Badge tone="danger" icon="clock">
    En retard
  </Badge>
);

/* --- Éléments du compte rendu --- */

export const Timestamp: React.FC<{ seconds: number | null }> = ({ seconds }) =>
  seconds === null ? null : (
    <span className="timestamp" title="Moment de l'enregistrement où commence le passage cité">
      <Icon name="clock" size={12} strokeWidth={2} />
      {formatTimestamp(seconds)}
    </span>
  );

/** Citation littérale de la transcription (preuve de chaque élément extrait). */
export const SourceQuote: React.FC<{ source: string }> = ({ source }) => (
  <blockquote className="quote" cite="#transcription">
    <Icon name="quote" size={14} />
    <span>
      <span className="sr-only">Citation source : </span>« {source} »
    </span>
  </blockquote>
);

/** Encadré « à vérifier » : motif et bouton de confirmation. */
export const VerifyNotice: React.FC<{ reason: string | null; onConfirm?: () => void; busy?: boolean }> = ({
  reason,
  onConfirm,
  busy,
}) => (
  <div className="verify" role="note">
    <Icon name="alert" size={16} />
    <span className="verify__reason">
      <strong>À vérifier : </strong>
      {reason || 'vérification requise.'}
    </span>
    {onConfirm && (
      <button className="btn btn--secondary btn--sm" onClick={onConfirm} disabled={busy}>
        <Icon name="check" size={14} strokeWidth={2.25} /> Confirmer
      </button>
    )}
  </div>
);

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
}

/** Responsable avec ses initiales (ou mention « Non assigné »). */
export const Person: React.FC<{ name: string | null }> = ({ name }) =>
  name ? (
    <span className="person">
      <span className="avatar" aria-hidden="true">
        {initials(name)}
      </span>
      {name}
    </span>
  ) : (
    <span className="person muted">
      <Icon name="user" size={16} /> Non assigné
    </span>
  );

/* --- États : chargement, vide, erreur --- */

export const Skeleton: React.FC<{ width?: string | number; height?: number; style?: React.CSSProperties }> = ({
  width = '100%',
  height = 14,
  style,
}) => <span className="skeleton" style={{ width, height, ...style }} aria-hidden="true" />;

/** Liste fantôme pendant un chargement. */
export const SkeletonList: React.FC<{ rows?: number; label: string }> = ({ rows = 4, label }) => (
  <div className="list" role="status" aria-label={label}>
    {Array.from({ length: rows }, (_, i) => (
      <div className="list-item" key={i}>
        <Skeleton width={38} height={38} style={{ borderRadius: 10 }} />
        <div className="list-item__main stack" style={{ gap: 8 }}>
          <Skeleton width={`${55 - i * 6}%`} height={14} />
          <Skeleton width="30%" height={10} />
        </div>
        <Skeleton width={70} height={20} style={{ borderRadius: 999 }} />
      </div>
    ))}
    <span className="sr-only">{label}</span>
  </div>
);

export const PageSkeleton: React.FC<{ label: string }> = ({ label }) => (
  <div className="page" role="status" aria-label={label}>
    <div className="stack">
      <Skeleton width={120} height={12} />
      <Skeleton width="45%" height={30} />
      <Skeleton width="65%" height={14} />
    </div>
    <div className="card">
      <SkeletonList rows={3} label={label} />
    </div>
  </div>
);

type Illustration = 'meetings' | 'tasks' | 'search' | 'done' | 'contacts' | 'mic';

/** Illustrations simples en SVG (couleur d'accent, adaptées aux deux thèmes). */
const ILLUSTRATIONS: Record<Illustration, React.ReactNode> = {
  meetings: (
    <>
      <rect x="22" y="14" width="76" height="92" rx="10" fill="var(--accent-soft)" />
      <rect x="34" y="30" width="40" height="6" rx="3" fill="currentColor" opacity="0.9" />
      <rect x="34" y="46" width="52" height="5" rx="2.5" fill="currentColor" opacity="0.35" />
      <rect x="34" y="58" width="46" height="5" rx="2.5" fill="currentColor" opacity="0.35" />
      <rect x="34" y="70" width="30" height="5" rx="2.5" fill="currentColor" opacity="0.35" />
      <circle cx="92" cy="92" r="16" fill="currentColor" />
      <path d="M86 92h12M92 86v12" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
    </>
  ),
  tasks: (
    <>
      <rect x="18" y="20" width="84" height="80" rx="12" fill="var(--accent-soft)" />
      {[38, 58, 78].map((y, i) => (
        <g key={y}>
          <rect x="32" y={y - 7} width="14" height="14" rx="4" fill={i === 0 ? 'currentColor' : 'none'} stroke="currentColor" strokeWidth="2.5" />
          {i === 0 && <path d={`M35.5 ${y} l3 3 l5-6`} stroke="#fff" strokeWidth="2.5" fill="none" strokeLinecap="round" />}
          <rect x="54" y={y - 3} width={i === 1 ? 36 : 30} height="6" rx="3" fill="currentColor" opacity={i === 0 ? 0.35 : 0.6} />
        </g>
      ))}
    </>
  ),
  search: (
    <>
      <rect x="16" y="24" width="72" height="72" rx="14" fill="var(--accent-soft)" />
      <circle cx="56" cy="56" r="20" fill="none" stroke="currentColor" strokeWidth="5" />
      <path d="M71 71l18 18" stroke="currentColor" strokeWidth="6" strokeLinecap="round" />
    </>
  ),
  done: (
    <>
      <circle cx="60" cy="60" r="42" fill="var(--accent-soft)" />
      <circle cx="60" cy="60" r="24" fill="currentColor" />
      <path d="M49 60l8 8 15-16" stroke="#fff" strokeWidth="5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </>
  ),
  contacts: (
    <>
      <rect x="18" y="22" width="84" height="76" rx="12" fill="var(--accent-soft)" />
      <circle cx="46" cy="52" r="11" fill="currentColor" />
      <path d="M28 82a18 18 0 0 1 36 0" fill="currentColor" />
      <rect x="72" y="46" width="20" height="5" rx="2.5" fill="currentColor" opacity="0.4" />
      <rect x="72" y="58" width="14" height="5" rx="2.5" fill="currentColor" opacity="0.4" />
    </>
  ),
  mic: (
    <>
      <circle cx="60" cy="60" r="44" fill="var(--accent-soft)" />
      <rect x="49" y="30" width="22" height="40" rx="11" fill="currentColor" />
      <path d="M40 58a20 20 0 0 0 40 0M60 78v12" stroke="currentColor" strokeWidth="4.5" fill="none" strokeLinecap="round" />
    </>
  ),
};

export const EmptyState: React.FC<{
  art: Illustration;
  title: string;
  text?: React.ReactNode;
  action?: React.ReactNode;
  compact?: boolean;
}> = ({ art, title, text, action, compact }) => (
  <div className={`empty ${compact ? 'empty--compact' : ''}`}>
    <svg className="empty__art" width={compact ? 84 : 112} height={compact ? 84 : 112} viewBox="0 0 120 120" aria-hidden="true">
      {ILLUSTRATIONS[art]}
    </svg>
    <p className="empty__title">{title}</p>
    {text && <p className="empty__text">{text}</p>}
    {action}
  </div>
);

export const ErrorState: React.FC<{ message: string; onRetry?: () => void }> = ({ message, onRetry }) => (
  <div className="empty empty--compact" role="alert">
    <span className="dialog__icon">
      <Icon name="alert" size={20} />
    </span>
    <p className="empty__title">Impossible d'afficher ce contenu</p>
    <p className="empty__text">{message}</p>
    {onRetry && (
      <button className="btn btn--secondary" onClick={onRetry}>
        <Icon name="refresh" size={16} /> Réessayer
      </button>
    )}
  </div>
);

export const Alert: React.FC<{
  tone?: 'danger' | 'warning' | 'success' | 'info';
  title?: string;
  children?: React.ReactNode;
}> = ({ tone = 'info', title, children }) => (
  <div className={`alert alert--${tone}`} role={tone === 'danger' ? 'alert' : 'status'}>
    <Icon name={tone === 'success' ? 'check' : tone === 'info' ? 'info' : 'alert'} size={18} />
    <div className="alert__body">
      {title && <span className="alert__title">{title}</span>}
      {children && <span>{children}</span>}
    </div>
  </div>
);
