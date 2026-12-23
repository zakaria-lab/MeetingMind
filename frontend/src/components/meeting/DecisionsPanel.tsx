import React, { useId, useState } from 'react';
import { api, Decision, DecisionUpdate, MeetingDetail } from '../../api';
import { useConfirm, useToast } from '../ui/feedback';
import { Icon } from '../ui/Icon';
import { EmptyState, errorMessage, SourceQuote, Timestamp, VerifyNotice } from '../ui/primitives';

interface Props {
  meeting: MeetingDetail;
  onChanged: () => Promise<void>;
}

interface Draft {
  texte: string;
  source: string;
}

const EMPTY: Draft = { texte: '', source: '' };

/** Formulaire d'ajout ou de modification d'une décision. */
const DecisionForm: React.FC<{
  initial: Draft;
  submitLabel: string;
  onSubmit: (draft: Draft) => Promise<void>;
  onCancel: () => void;
}> = ({ initial, submitLabel, onSubmit, onCancel }) => {
  const [draft, setDraft] = useState<Draft>(initial);
  const [saving, setSaving] = useState<boolean>(false);
  const uid = useId();
  const valid = draft.texte.trim() !== '' && draft.source.trim() !== '';

  return (
    <form
      className="edit-panel"
      onSubmit={(e) => {
        e.preventDefault();
        if (!valid) return;
        setSaving(true);
        void onSubmit({ texte: draft.texte.trim(), source: draft.source.trim() }).finally(() => setSaving(false));
      }}
    >
      <div className="field">
        <label className="label" htmlFor={`${uid}-texte`}>
          Décision <span className="req">*</span>
        </label>
        <textarea id={`${uid}-texte`} className="textarea" rows={2} value={draft.texte} onChange={(e) => setDraft({ ...draft, texte: e.target.value })} />
      </div>
      <div className="field">
        <label className="label" htmlFor={`${uid}-source`}>
          Citation source <span className="req">*</span>
        </label>
        <textarea id={`${uid}-source`} className="textarea" rows={2} value={draft.source} onChange={(e) => setDraft({ ...draft, source: e.target.value })} />
        <span className="hint">Passage copié mot pour mot de la transcription, sans « Nom : ».</span>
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

/** Décisions actées : citation, horodatage, vérification, ajout, correction, suppression. */
export const DecisionsPanel: React.FC<Props> = ({ meeting, onChanged }) => {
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

  const save = async (decision: Decision, draft: Draft) => {
    // Seuls les champs modifiés sont envoyés ; sans modification, c'est une confirmation.
    const changes: DecisionUpdate = {};
    if (draft.texte !== decision.texte) changes.texte = draft.texte;
    if (draft.source !== decision.source) changes.source = draft.source;
    if (Object.keys(changes).length === 0) changes.a_verifier = false;
    if (await run(decision.id, () => api.patchDecision(meeting.id, decision.id, changes), 'Décision mise à jour.')) {
      setEditingId(null);
    }
  };

  const remove = async (decision: Decision) => {
    const ok = await confirm({
      title: 'Supprimer cette décision ?',
      message: `« ${decision.texte} » sera retirée du compte rendu. Cette action est définitive.`,
      confirmLabel: 'Supprimer',
      danger: true,
    });
    if (ok) await run(decision.id, () => api.deleteDecision(meeting.id, decision.id), 'Décision supprimée.');
  };

  return (
    <section className="card" aria-label="Décisions">
      <div className="card__header">
        <div>
          <h2 className="card__title">Décisions actées</h2>
          <p className="card__subtitle">Uniquement ce qui a été réellement tranché pendant la réunion.</p>
        </div>
        {!adding && (
          <button className="btn btn--secondary btn--sm" onClick={() => setAdding(true)}>
            <Icon name="plus" size={14} strokeWidth={2} /> Ajouter
          </button>
        )}
      </div>

      {adding && (
        <div className="card__body">
          <DecisionForm
            initial={EMPTY}
            submitLabel="Ajouter la décision"
            onCancel={() => setAdding(false)}
            onSubmit={async (draft) => {
              if (await run(null, () => api.addDecision(meeting.id, draft), 'Décision ajoutée.')) setAdding(false);
            }}
          />
        </div>
      )}

      {meeting.decisions.length === 0 && !adding ? (
        <EmptyState compact art="tasks" title="Aucune décision" text="Aucune décision n'a été actée dans cette réunion." />
      ) : (
        <div>
          {meeting.decisions.map((decision) => (
            <article key={decision.id} className={`item ${decision.a_verifier ? 'item--flagged' : ''}`}>
              {editingId === decision.id ? (
                <DecisionForm
                  initial={{ texte: decision.texte, source: decision.source }}
                  submitLabel="Enregistrer"
                  onCancel={() => setEditingId(null)}
                  onSubmit={(draft) => save(decision, draft)}
                />
              ) : (
                <>
                  <div className="item__top">
                    <p className="item__title">{decision.texte}</p>
                    <div className="item__actions">
                      <button className="icon-btn" aria-label="Modifier la décision" onClick={() => setEditingId(decision.id)}>
                        <Icon name="edit" size={16} />
                      </button>
                      <button className="icon-btn icon-btn--danger" aria-label="Supprimer la décision" onClick={() => void remove(decision)}>
                        <Icon name="trash" size={16} />
                      </button>
                    </div>
                  </div>
                  <div className="item__meta">
                    <Timestamp seconds={decision.debut_secondes} />
                  </div>
                  <SourceQuote source={decision.source} />
                  {decision.a_verifier && (
                    <VerifyNotice
                      reason={decision.raison_verification}
                      busy={busyId === decision.id}
                      onConfirm={() =>
                        void run(decision.id, () => api.patchDecision(meeting.id, decision.id, { a_verifier: false }), 'Décision confirmée.')
                      }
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
