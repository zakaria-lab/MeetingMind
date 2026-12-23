import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, MeetingSummary, Recording, Task } from '../api';
import { formatDateFr } from '../dates';
import { STATUS_LABELS } from '../recording/status';
import { isDueSoon, isOverdue, relativeDeadline } from '../tasks';
import { Icon, IconName } from '../components/ui/Icon';
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  errorMessage,
  MeetingStatusBadge,
  OverdueBadge,
  PageHeader,
  Person,
  Skeleton,
  SkeletonList,
  VerifyBadge,
} from '../components/ui/primitives';

interface DashboardData {
  meetings: MeetingSummary[];
  tasks: Task[];
  recordings: Recording[];
}

const StatCard: React.FC<{ to: string; label: string; value: number | null; icon: IconName; tone?: string; hint?: string }> = ({
  to,
  label,
  value,
  icon,
  tone,
  hint,
}) => (
  <Link to={to} className="card card--interactive stat">
    <span className="stat__label">
      <span className={`stat__icon ${tone ? `stat__icon--${tone}` : ''}`}>
        <Icon name={icon} size={16} />
      </span>
      {label}
    </span>
    {value === null ? <Skeleton width={56} height={36} /> : <span className="stat__value">{value}</span>}
    {hint && <span className="muted text-xs">{hint}</span>}
  </Link>
);

/** Tableau de bord : chiffres clés, échéances, réunions récentes, éléments à vérifier. */
export const DashboardPage: React.FC = () => {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [meetings, tasks, recordings] = await Promise.all([api.getMeetings(), api.getTasks(), api.getRecordings()]);
      setData({ meetings, tasks, recordings });
    } catch (err) {
      setError(errorMessage(err, 'Impossible de charger le tableau de bord.'));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const view = useMemo(() => {
    if (!data) return null;
    const open = data.tasks.filter((t) => t.statut !== 'terminee');
    const overdue = open.filter((t) => isOverdue(t));
    const upcoming = open
      .filter((t) => isOverdue(t) || isDueSoon(t, 7))
      .sort((a, b) => (a.echeance_date ?? '').localeCompare(b.echeance_date ?? ''))
      .slice(0, 6);
    const toVerify = data.tasks.filter((t) => t.a_verifier);
    const drafts = data.meetings.filter((m) => m.statut === 'brouillon');
    const inProgress = data.recordings.filter((r) => r.statut !== 'termine');
    return { open, overdue, upcoming, toVerify, drafts, inProgress, recent: data.meetings.slice(0, 5) };
  }, [data]);

  const meetingTitle = (id: number) => data?.meetings.find((m) => m.id === id)?.titre ?? `Réunion n° ${id}`;

  return (
    <div className="page">
      <PageHeader
        eyebrow={new Date().toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' })}
        title={
          <>
            Vos réunions, <span className="accent">transformées en actions</span>
          </>
        }
        lead="Enregistrez ou importez une réunion : l'IA prépare le compte rendu, vous le vérifiez, puis les tâches partent dans l'agenda."
        actions={
          <>
            <Link to="/import" className="btn btn--secondary">
              <Icon name="upload" size={16} /> Importer
            </Link>
            <Link to="/record" className="btn btn--primary">
              <Icon name="mic" size={16} strokeWidth={2} /> Enregistrer
            </Link>
          </>
        }
      />

      {error && (
        <div className="card">
          <ErrorState message={error} onRetry={() => void load()} />
        </div>
      )}

      {!error && (
        <>
          <div className="grid grid--stats">
            <StatCard to="/meetings" label="Réunions" value={data ? data.meetings.length : null} icon="file" hint={view ? `${view.drafts.length} en brouillon` : undefined} />
            <StatCard to="/tasks" label="Tâches ouvertes" value={view ? view.open.length : null} icon="tasks" tone="success" />
            <StatCard to="/tasks?retard=1" label="En retard" value={view ? view.overdue.length : null} icon="clock" tone="danger" />
            <StatCard to="/tasks" label="À vérifier" value={view ? view.toVerify.length : null} icon="alert" tone="warning" hint="tâches signalées par les garde-fous" />
          </div>

          {view && view.inProgress.length > 0 && (
            <Card title="Enregistrements en cours" icon="mic" bodyless>
              <div className="list">
                {view.inProgress.map((rec) => (
                  <Link key={rec.id} to={`/recordings/${rec.id}`} className="list-item">
                    <span className="list-item__icon">
                      <Icon name="wave" size={18} />
                    </span>
                    <span className="list-item__main">
                      <span className="list-item__title">{rec.titre}</span>
                      <span className="list-item__meta">
                        <span>{formatDateFr(rec.date_reunion)}</span>
                      </span>
                    </span>
                    <Badge tone={rec.statut === 'erreur' ? 'danger' : rec.statut === 'relecture' ? 'warning' : 'accent'} dot>
                      {STATUS_LABELS[rec.statut]}
                    </Badge>
                  </Link>
                ))}
              </div>
            </Card>
          )}

          <div className="grid grid--2">
            <Card
              title="Échéances proches"
              icon="calendar"
              subtitle="Retards et 7 prochains jours"
              actions={
                <Link to="/tasks" className="link-btn">
                  Toutes les tâches <Icon name="arrowRight" size={14} />
                </Link>
              }
              bodyless
            >
              {!view ? (
                <SkeletonList rows={3} label="Chargement des échéances" />
              ) : view.upcoming.length === 0 ? (
                <EmptyState compact art="done" title="Rien d'urgent" text="Aucune tâche en retard ni à échéance dans les 7 jours." />
              ) : (
                <div className="list">
                  {view.upcoming.map((task) => (
                    <Link key={task.id} to={`/meetings/${task.meeting_id}`} className="list-item">
                      <span className="list-item__main">
                        <span className="list-item__title">{task.description}</span>
                        <span className="list-item__meta">
                          <Person name={task.responsable} />
                        </span>
                      </span>
                      {isOverdue(task) ? (
                        <OverdueBadge />
                      ) : (
                        <Badge tone="accent" icon="calendar">
                          {relativeDeadline(task.echeance_date as string)}
                        </Badge>
                      )}
                    </Link>
                  ))}
                </div>
              )}
            </Card>

            <Card
              title="Réunions récentes"
              icon="file"
              actions={
                <Link to="/meetings" className="link-btn">
                  Historique <Icon name="arrowRight" size={14} />
                </Link>
              }
              bodyless
            >
              {!view ? (
                <SkeletonList rows={3} label="Chargement des réunions" />
              ) : view.recent.length === 0 ? (
                <EmptyState
                  compact
                  art="meetings"
                  title="Aucune réunion"
                  text="Enregistrez votre prochaine réunion ou importez une transcription."
                />
              ) : (
                <div className="list">
                  {view.recent.map((meeting) => (
                    <Link key={meeting.id} to={`/meetings/${meeting.id}`} className="list-item">
                      <span className="list-item__icon">
                        <Icon name={meeting.origine === 'enregistrement' ? 'mic' : 'file'} size={18} />
                      </span>
                      <span className="list-item__main">
                        <span className="list-item__title">{meeting.titre}</span>
                        <span className="list-item__meta">
                          <span>{formatDateFr(meeting.date_reunion)}</span>
                        </span>
                      </span>
                      <MeetingStatusBadge statut={meeting.statut} />
                    </Link>
                  ))}
                </div>
              )}
            </Card>
          </div>

          {view && view.toVerify.length > 0 && (
            <Card title="Éléments à vérifier" icon="alert" subtitle="Responsable absent, citation introuvable ou échéance ambiguë : à confirmer avant validation" bodyless>
              <div className="list">
                {view.toVerify.slice(0, 6).map((task) => (
                  <Link key={task.id} to={`/meetings/${task.meeting_id}`} className="list-item">
                    <span className="list-item__main">
                      <span className="list-item__title">{task.description}</span>
                      <span className="list-item__meta">
                        <span>{meetingTitle(task.meeting_id)}</span>
                        {task.raison_verification && <span>{task.raison_verification}</span>}
                      </span>
                    </span>
                    <VerifyBadge reason={task.raison_verification} />
                  </Link>
                ))}
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  );
};
