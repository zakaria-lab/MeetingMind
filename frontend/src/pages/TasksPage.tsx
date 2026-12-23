import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, Task, TaskStatus } from '../api';
import { formatDateFr } from '../dates';
import { isOverdue, relativeDeadline } from '../tasks';
import { useToast } from '../components/ui/feedback';
import { Icon } from '../components/ui/Icon';
import {
  Badge,
  EmptyState,
  ErrorState,
  errorMessage,
  OverdueBadge,
  PageHeader,
  Person,
  SkeletonList,
  TASK_STATUS_LABELS,
  VerifyBadge,
} from '../components/ui/primitives';

type View = 'table' | 'board';
const STATUSES = Object.keys(TASK_STATUS_LABELS) as TaskStatus[];
const VIEW_KEY = 'meetingmind-tasks-view';

const Deadline: React.FC<{ task: Task }> = ({ task }) =>
  task.echeance_date ? (
    <span className={isOverdue(task) ? 'text-danger strong' : ''} title={task.echeance_texte ?? undefined}>
      {formatDateFr(task.echeance_date)}
      {task.statut !== 'terminee' && <span className="cell-sub">{relativeDeadline(task.echeance_date)}</span>}
    </span>
  ) : task.echeance_texte ? (
    <span className="muted" title="Expression non convertie en date">
      « {task.echeance_texte} »
    </span>
  ) : (
    <span className="muted">—</span>
  );

const StatusSelect: React.FC<{ task: Task; onChange: (task: Task, statut: TaskStatus) => void; disabled: boolean }> = ({
  task,
  onChange,
  disabled,
}) => (
  <select
    className="select"
    style={{ minHeight: 32, paddingTop: 4, paddingBottom: 4, width: 'auto' }}
    value={task.statut}
    disabled={disabled}
    aria-label={`Statut de la tâche « ${task.description} »`}
    onChange={(e) => onChange(task, e.target.value as TaskStatus)}
  >
    {STATUSES.map((s) => (
      <option key={s} value={s}>
        {TASK_STATUS_LABELS[s]}
      </option>
    ))}
  </select>
);

/** Suivi transverse des tâches : tableau ou colonnes, filtres, retards mis en évidence. */
export const TasksPage: React.FC = () => {
  const toast = useToast();
  const [searchParams] = useSearchParams();
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<TaskStatus | ''>('');
  const [responsible, setResponsible] = useState<string>('');
  const [overdueOnly, setOverdueOnly] = useState<boolean>(searchParams.get('retard') === '1');
  const [view, setView] = useState<View>(() => (window.localStorage.getItem(VIEW_KEY) === 'board' ? 'board' : 'table'));
  const [busyId, setBusyId] = useState<number | null>(null);

  const load = useCallback(async () => {
    setError(null);
    setTasks(null);
    try {
      setTasks(await api.getTasks({ statut: statusFilter || undefined, en_retard: overdueOnly ? true : undefined }));
    } catch (err) {
      setError(errorMessage(err, 'Impossible de charger les tâches.'));
    }
  }, [statusFilter, overdueOnly]);

  useEffect(() => {
    void load();
  }, [load]);

  const changeView = (next: View) => {
    setView(next);
    try {
      window.localStorage.setItem(VIEW_KEY, next);
    } catch {
      // Préférence non mémorisée : sans conséquence.
    }
  };

  // Filtre responsable appliqué localement, au fil de la saisie (même règle que le serveur : sans casse).
  const visible = useMemo(() => {
    const needle = responsible.trim().toLowerCase();
    return (tasks ?? []).filter((t) => !needle || (t.responsable ?? '').toLowerCase().includes(needle));
  }, [tasks, responsible]);

  const people = useMemo(
    () => Array.from(new Set((tasks ?? []).map((t) => t.responsable).filter((n): n is string => !!n))).sort((a, b) => a.localeCompare(b, 'fr')),
    [tasks]
  );

  const changeStatus = async (task: Task, statut: TaskStatus) => {
    setBusyId(task.id);
    try {
      const updated = await api.patchTaskDirect(task.id, { statut });
      // Un changement de statut ne lève pas « À vérifier » : la tâche renvoyée fait foi.
      setTasks((list) => (list ?? []).map((t) => (t.id === task.id ? updated : t)));
      toast.success(`« ${task.description} » : ${TASK_STATUS_LABELS[statut].toLowerCase()}.`);
    } catch (err) {
      toast.error(errorMessage(err, 'Échec de la mise à jour du statut.'));
    } finally {
      setBusyId(null);
    }
  };

  const filtersActive = statusFilter !== '' || overdueOnly || responsible.trim() !== '';
  const overdueCount = (tasks ?? []).filter((t) => isOverdue(t)).length;

  return (
    <div className="page">
      <PageHeader
        title="Tâches"
        lead="Toutes les actions issues de vos réunions. Les tâches en retard sont signalées en rouge."
        actions={
          <div className="segmented" role="group" aria-label="Affichage">
            <button type="button" aria-pressed={view === 'table'} onClick={() => changeView('table')}>
              <Icon name="table" size={16} /> Tableau
            </button>
            <button type="button" aria-pressed={view === 'board'} onClick={() => changeView('board')}>
              <Icon name="columns" size={16} /> Colonnes
            </button>
          </div>
        }
      />

      <div className="row" role="search" aria-label="Filtres des tâches">
        <label className="search">
          <span className="sr-only">Filtrer par responsable</span>
          <Icon name="user" size={16} />
          <input
            className="input input--search"
            list="responsables"
            placeholder="Responsable…"
            value={responsible}
            onChange={(e) => setResponsible(e.target.value)}
          />
          <datalist id="responsables">
            {people.map((p) => (
              <option key={p} value={p} />
            ))}
          </datalist>
        </label>
        <label className="sr-only" htmlFor="statut-filter">
          Filtrer par statut
        </label>
        <select
          id="statut-filter"
          className="select"
          style={{ width: 'auto' }}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as TaskStatus | '')}
        >
          <option value="">Tous les statuts</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {TASK_STATUS_LABELS[s]}
            </option>
          ))}
        </select>
        <button type="button" className={`btn ${overdueOnly ? 'btn--danger' : 'btn--secondary'}`} aria-pressed={overdueOnly} onClick={() => setOverdueOnly((v) => !v)}>
          <Icon name="clock" size={16} /> En retard{!overdueOnly && overdueCount > 0 ? ` (${overdueCount})` : ''}
        </button>
        {filtersActive && (
          <button
            type="button"
            className="btn btn--ghost"
            onClick={() => {
              setStatusFilter('');
              setResponsible('');
              setOverdueOnly(false);
            }}
          >
            <Icon name="x" size={14} /> Effacer
          </button>
        )}
      </div>

      {error ? (
        <div className="card">
          <ErrorState message={error} onRetry={() => void load()} />
        </div>
      ) : tasks === null ? (
        <div className="card">
          <SkeletonList rows={5} label="Chargement des tâches" />
        </div>
      ) : visible.length === 0 ? (
        <div className="card">
          {filtersActive ? (
            <EmptyState art="search" title="Aucune tâche ne correspond" text="Modifiez ou effacez les filtres." />
          ) : (
            <EmptyState
              art="tasks"
              title="Aucune tâche pour l'instant"
              text="Les tâches apparaissent ici dès qu'une réunion est analysée."
              action={
                <Link to="/record" className="btn btn--primary">
                  <Icon name="mic" size={16} /> Enregistrer une réunion
                </Link>
              }
            />
          )}
        </div>
      ) : view === 'table' ? (
        <div className="card table-wrap">
          <table className="table">
            <caption className="sr-only">Tâches ({visible.length})</caption>
            <thead>
              <tr>
                <th scope="col">Tâche</th>
                <th scope="col">Responsable</th>
                <th scope="col">Échéance</th>
                <th scope="col">Statut</th>
                <th scope="col">Alertes</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((task) => (
                <tr key={task.id} className={isOverdue(task) ? 'is-overdue' : undefined}>
                  <td style={{ minWidth: 260 }}>
                    <div className="cell-main">{task.description}</div>
                    <div className="cell-sub">
                      <Link to={`/meetings/${task.meeting_id}?onglet=taches`}>Voir la réunion</Link> · « {task.source} »
                    </div>
                  </td>
                  <td>
                    <Person name={task.responsable} />
                  </td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    <Deadline task={task} />
                  </td>
                  <td>
                    <StatusSelect task={task} onChange={(t, s) => void changeStatus(t, s)} disabled={busyId === task.id} />
                  </td>
                  <td>
                    <div className="row">
                      {isOverdue(task) && <OverdueBadge />}
                      {task.a_verifier && <VerifyBadge reason={task.raison_verification} />}
                      {task.calendar_event_id && (
                        <Badge tone="accent" icon="calendar" title="Dans Google Agenda">
                          Agenda
                        </Badge>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="board">
          {STATUSES.map((status) => {
            const column = visible.filter((t) => t.statut === status);
            return (
              <section key={status} className="board__col" aria-label={`${TASK_STATUS_LABELS[status]} (${column.length})`}>
                <div className="board__head">
                  <span>{TASK_STATUS_LABELS[status]}</span>
                  <span className="tab__count">{column.length}</span>
                </div>
                {column.length === 0 && <p className="muted text-sm" style={{ padding: '0 var(--sp-2) var(--sp-2)' }}>Aucune tâche.</p>}
                {column.map((task) => (
                  <article key={task.id} className={`task-card ${isOverdue(task) ? 'is-overdue' : ''}`}>
                    <Link to={`/meetings/${task.meeting_id}?onglet=taches`} className="task-card__title" style={{ color: 'inherit' }}>
                      {task.description}
                    </Link>
                    <div className="task-card__meta">
                      <Person name={task.responsable} />
                      {task.echeance_date && (
                        <span>
                          <Icon name="calendar" size={13} /> {formatDateFr(task.echeance_date)}
                        </span>
                      )}
                    </div>
                    <div className="row row--between">
                      <div className="row">
                        {isOverdue(task) && <OverdueBadge />}
                        {task.a_verifier && <VerifyBadge reason={task.raison_verification} />}
                      </div>
                      <StatusSelect task={task} onChange={(t, s) => void changeStatus(t, s)} disabled={busyId === task.id} />
                    </div>
                  </article>
                ))}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
};
