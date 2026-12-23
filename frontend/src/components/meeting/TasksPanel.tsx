import React, { useId, useState } from 'react';
import { api, MeetingDetail, Task, TaskStatus, TaskUpdate } from '../../api';
import { formatDateFr } from '../../dates';
import { isOverdue } from '../../tasks';
import { useConfirm, useToast } from '../ui/feedback';
import { Icon } from '../ui/Icon';
import {
  Badge,
  EmptyState,
  errorMessage,
  OverdueBadge,
  Person,
  SourceQuote,
  TASK_STATUS_LABELS,
  Timestamp,
  VerifyNotice,
} from '../ui/primitives';

interface Props {
  meeting: MeetingDetail;
  onChanged: () => Promise<void>;
}

interface Draft {
  description: string;
  responsable: string;
  echeance_texte: string;
  echeance_date: string;
  statut: TaskStatus;
  source: string;
}

const EMPTY: Draft = { description: '', responsable: '', echeance_texte: '', echeance_date: '', statut: 'a_faire', source: '' };
const orNull = (value: string): string | null => value.trim() || null;

const toDraft = (task: Task): Draft => ({
  description: task.description,
  responsable: task.responsable ?? '',
  echeance_texte: task.echeance_texte ?? '',
  echeance_date: task.echeance_date ?? '',
  statut: task.statut,
  source: task.source,
});

/** Formulaire d'ajout ou de modification d'une tâche. */
const TaskForm: React.FC<{
  initial: Draft;
  submitLabel: string;
  onSubmit: (draft: Draft) => Promise<void>;
  onCancel: () => void;
}> = ({ initial, submitLabel, onSubmit, onCancel }) => {
  const [draft, setDraft] = useState<Draft>(initial);
  const [saving, setSaving] = useState<boolean>(false);
  const uid = useId();
  const set = (key: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setDraft({ ...draft, [key]: e.target.value });
  const valid = draft.description.trim() !== '' && draft.source.trim() !== '';

  return (
    <form
      className="edit-panel"
      onSubmit={(e) => {
        e.preventDefault();
        if (!valid) return;
        setSaving(true);
        void onSubmit(draft).finally(() => setSaving(false));
      }}
    >
      <div className="field">
        <label className="label" htmlFor={`${uid}-desc`}>
          Description <span className="req">*</span>
        </label>
        <input id={`${uid}-desc`} className="input" value={draft.description} onChange={set('description')} />
      </div>
      <div className="form-grid">
        <div className="field">
          <label className="label" htmlFor={`${uid}-resp`}>
            Responsable
          </label>
          <input id={`${uid}-resp`} className="input" value={draft.responsable} onChange={set('responsable')} placeholder="Vide si non nommé" />
        </div>
        <div className="field">
          <label className="label" htmlFor={`${uid}-statut`}>
            Statut
          </label>
          <select id={`${uid}-statut`} className="select" value={draft.statut} onChange={set('statut')}>
            {(Object.keys(TASK_STATUS_LABELS) as TaskStatus[]).map((s) => (
              <option key={s} value={s}>
                {TASK_STATUS_LABELS[s]}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label className="label" htmlFor={`${uid}-ech-texte`}>
            Échéance (texte)
          </label>
          <input id={`${uid}-ech-texte`} className="input" value={draft.echeance_texte} onChange={set('echeance_texte')} placeholder="ex. vendredi prochain" />
          <span className="hint">La date est recalculée par le serveur si seul ce texte change.</span>
        </div>
        <div className="field">
          <label className="label" htmlFor={`${uid}-ech-date`}>
            Échéance (date)
          </label>
          <input id={`${uid}-ech-date`} type="date" className="input" value={draft.echeance_date} onChange={set('echeance_date')} />
        </div>
      </div>
      <div className="field">
        <label className="label" htmlFor={`${uid}-source`}>
          Citation source <span className="req">*</span>
        </label>
        <textarea id={`${uid}-source`} className="textarea" rows={2} value={draft.source} onChange={set('source')} />
      </div>
      <div className="form-actions">
        <button type="submit" className="btn btn--primary btn--sm" disabled={!valid || saving}>
          {submitLabel}
        </button>
        <button type="button" className="btn btn--ghost btn--sm" onClick={onCancel} disabled={saving}>
          Annuler
        </button>
      </div>
    </form>
  );
};

/** Tâches de la réunion : responsable, échéance, statut, citation, vérification. */
export const TasksPanel: React.FC<Props> = ({ meeting, onChanged }) => {
  const toast = useToast();
  const confirm = useConfirm();
  const [adding, setAdding] = useState<boolean>(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const run = async (id: number | null, action: () => Promise<unknown>, success: string) => {
    setBusyId(id);
    try {
      await action();
      await onChanged();
      toast.success(success);
      return true;
    } catch (err) {
      toast.error(errorMessage(err, 'Action impossible.'));
      return false;
    } finally {
      setBusyId(null);
    }
  };

  const save = async (task: Task, draft: Draft) => {
    // Seuls les champs modifiés sont envoyés. Si seul le texte d'échéance change,
    // la date n'est pas envoyée : le serveur la recalcule (jamais devinée ici).
    const changes: TaskUpdate = {};
    if (draft.description.trim() !== task.description) changes.description = draft.description.trim();
    if (orNull(draft.responsable) !== task.responsable) changes.responsable = orNull(draft.responsable);
    if (orNull(draft.echeance_texte) !== task.echeance_texte) changes.echeance_texte = orNull(draft.echeance_texte);
    if ((draft.echeance_date || null) !== task.echeance_date) changes.echeance_date = draft.echeance_date || null;
    if (draft.source.trim() !== task.source) changes.source = draft.source.trim();
    if (draft.statut !== task.statut) changes.statut = draft.statut;
    const contentChanged = Object.keys(changes).some((key) => key !== 'statut');
    if (!contentChanged && task.a_verifier) changes.a_verifier = false;
    if (await run(task.id, () => api.patchTask(meeting.id, task.id, changes), 'Tâche mise à jour.')) setEditingId(null);
  };

  const remove = async (task: Task) => {
    const ok = await confirm({
      title: 'Supprimer cette tâche ?',
      message: `« ${task.description} » sera retirée du compte rendu et du suivi. Cette action est définitive.`,
      confirmLabel: 'Supprimer',
      danger: true,
    });
    if (ok) await run(task.id, () => api.deleteTask(meeting.id, task.id), 'Tâche supprimée.');
  };

  const add = async (draft: Draft) => {
    const ok = await run(
      null,
      () =>
        api.addTask(meeting.id, {
          description: draft.description.trim(),
          responsable: orNull(draft.responsable),
          echeance_texte: orNull(draft.echeance_texte),
          echeance_date: draft.echeance_date || null,
          statut: draft.statut,
          source: draft.source.trim(),
        }),
      'Tâche ajoutée.'
    );
    if (ok) setAdding(false);
  };

  return (
    <section className="card" aria-label="Tâches">
      <div className="card__header">
        <div>
          <h2 className="card__title">Tâches</h2>
          <p className="card__subtitle">Envoyées à l'agenda et aux responsables après la validation.</p>
        </div>
        {!adding && (
          <button className="btn btn--secondary btn--sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size={14} strokeWidth={2} /> Ajouter
          </button>
        )}
      </div>

      {adding && (
        <div className="card__body">
          <TaskForm initial={EMPTY} submitLabel="Ajouter la tâche" onCancel={() => setAdding(false)} onSubmit={add} />
        </div>
      )}

      {meeting.tasks.length === 0 && !adding ? (
        <EmptyState compact art="tasks" title="Aucune tâche" text="Personne ne s'est engagé sur une action pendant cette réunion." />
      ) : (
        <div>
          {meeting.tasks.map((task) => (
            <article key={task.id} className={`item ${task.a_verifier ? 'item--flagged' : ''}`}>
              {editingId === task.id ? (
                <TaskForm initial={toDraft(task)} submitLabel="Enregistrer" onCancel={() => setEditingId(null)} onSubmit={(d) => save(task, d)} />
              ) : (
                <>
                  <div className="item__top">
                    <p className="item__title">{task.description}</p>
                    <div className="item__actions">
                      <button className="icon-btn" aria-label="Modifier la tâche" onClick={() => setEditingId(task.id)}>
                        <Icon name="edit" size={16} />
                      </button>
                      <button className="icon-btn icon-btn--danger" aria-label="Supprimer la tâche" onClick={() => void remove(task)}>
                        <Icon name="trash" size={16} />
                      </button>
                    </div>
                  </div>
                  <div className="item__meta">
                    <Person name={task.responsable} />
                    {task.echeance_date ? (
                      <Badge tone={isOverdue(task) ? 'danger' : 'neutral'} icon="calendar" title={task.echeance_texte ?? undefined}>
                        {formatDateFr(task.echeance_date)}
                        {task.echeance_texte ? ` · ${task.echeance_texte}` : ''}
                      </Badge>
                    ) : task.echeance_texte ? (
                      <Badge icon="calendar" title="Expression non convertie en date">
                        « {task.echeance_texte} »
                      </Badge>
                    ) : (
                      <Badge tone="neutral">Sans échéance</Badge>
                    )}
                    <Badge tone={task.statut === 'terminee' ? 'success' : task.statut === 'en_cours' ? 'accent' : 'neutral'} dot>
                      {TASK_STATUS_LABELS[task.statut]}
                    </Badge>
                    {isOverdue(task) && <OverdueBadge />}
                    {task.calendar_event_id && (
                      <Badge tone="accent" icon="calendar" title="Événement présent dans Google Agenda">
                        Dans l'agenda
                      </Badge>
                    )}
                    <Timestamp seconds={task.debut_secondes} />
                  </div>
                  <SourceQuote source={task.source} />
                  {task.a_verifier && (
                    <VerifyNotice
                      reason={task.raison_verification}
                      busy={busyId === task.id}
                      onConfirm={() => void run(task.id, () => api.patchTask(meeting.id, task.id, { a_verifier: false }), 'Tâche confirmée.')}
                    />
                  )}
                </>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
};
