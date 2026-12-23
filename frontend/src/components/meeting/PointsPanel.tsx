import React, { useState } from 'react';
import { api, DiscussionPoint, MeetingDetail, OpenPoint } from '../../api';
import { useConfirm, useToast } from '../ui/feedback';
import { Icon } from '../ui/Icon';
import { EmptyState, errorMessage, SourceQuote, Timestamp, VerifyNotice } from '../ui/primitives';

interface Props {
  meeting: MeetingDetail;
  onChanged: () => Promise<void>;
}

/**
 * Points discutés (titre, synthèse, citation, horodatage) et points ouverts
 * (questions laissées sans réponse) du compte rendu structuré.
 */
export const PointsPanel: React.FC<Props> = ({ meeting, onChanged }) => {
  const toast = useToast();
  const confirm = useConfirm();
  const [busy, setBusy] = useState<string | null>(null);

  const run = async (key: string, action: () => Promise<unknown>, success: string) => {
    setBusy(key);
    try {
      await action();
      await onChanged();
      toast.success(success);
    } catch (err) {
      toast.error(errorMessage(err, 'Action impossible.'));
    } finally {
      setBusy(null);
    }
  };

  const removeDiscussion = async (point: DiscussionPoint) => {
    if (await confirm({ title: 'Supprimer ce point ?', message: `« ${point.titre} » sera retiré du compte rendu.`, confirmLabel: 'Supprimer', danger: true })) {
      await run(`d${point.id}`, () => api.deleteDiscussionPoint(meeting.id, point.id), 'Point supprimé.');
    }
  };

  const removeOpen = async (point: OpenPoint) => {
    if (await confirm({ title: 'Supprimer ce point ouvert ?', message: `« ${point.question} » sera retiré du compte rendu.`, confirmLabel: 'Supprimer', danger: true })) {
      await run(`o${point.id}`, () => api.deleteOpenPoint(meeting.id, point.id), 'Point supprimé.');
    }
  };

  return (
    <div className="stack" style={{ gap: 'var(--sp-6)' }}>
      <section className="card" aria-label="Points discutés">
        <div className="card__header">
          <div>
            <h2 className="card__title">Points discutés</h2>
            <p className="card__subtitle">Les grands sujets de la réunion, dans l'ordre où ils ont été abordés.</p>
          </div>
        </div>
        {meeting.points_discutes.length === 0 ? (
          <EmptyState compact art="meetings" title="Aucun point discuté" text="Cette analyse n'a pas produit de points discutés (prompt v3, ou réunion très courte)." />
        ) : (
          meeting.points_discutes.map((point, index) => (
            <article key={point.id} className={`item ${point.a_verifier ? 'item--flagged' : ''}`}>
              <div className="item__top">
                <div className="row">
                  <span className="badge badge--outline">{index + 1}</span>
                  <h3 className="item__title">{point.titre}</h3>
                  <Timestamp seconds={point.debut_secondes} />
                </div>
                <div className="item__actions">
                  <button className="icon-btn icon-btn--danger" aria-label={`Supprimer le point « ${point.titre} »`} onClick={() => void removeDiscussion(point)}>
                    <Icon name="trash" size={16} />
                  </button>
                </div>
              </div>
              <p className="item__muted">{point.synthese}</p>
              <SourceQuote source={point.source} />
              {point.a_verifier && (
                <VerifyNotice
                  reason={point.raison_verification}
                  busy={busy === `d${point.id}`}
                  onConfirm={() => void run(`d${point.id}`, () => api.patchDiscussionPoint(meeting.id, point.id, { a_verifier: false }), 'Point confirmé.')}
                />
              )}
            </article>
          ))
        )}
      </section>

      <section className="card" aria-label="Points ouverts">
        <div className="card__header">
          <div>
            <h2 className="card__title">Points ouverts</h2>
            <p className="card__subtitle">Questions restées sans réponse ou reportées : ce ne sont pas des décisions.</p>
          </div>
        </div>
        {meeting.points_ouverts.length === 0 ? (
          <EmptyState compact art="done" title="Aucun point ouvert" text="Aucune question n'est restée en suspens." />
        ) : (
          meeting.points_ouverts.map((point) => (
            <article key={point.id} className={`item ${point.a_verifier ? 'item--flagged' : ''}`}>
              <div className="item__top">
                <div className="row">
                  <Icon name="help" size={18} className="muted" />
                  <p className="item__title">{point.question}</p>
                  <Timestamp seconds={point.debut_secondes} />
                </div>
                <div className="item__actions">
                  <button className="icon-btn icon-btn--danger" aria-label="Supprimer ce point ouvert" onClick={() => void removeOpen(point)}>
                    <Icon name="trash" size={16} />
                  </button>
                </div>
              </div>
              <SourceQuote source={point.source} />
              {point.a_verifier && (
                <VerifyNotice
                  reason={point.raison_verification}
                  busy={busy === `o${point.id}`}
                  onConfirm={() => void run(`o${point.id}`, () => api.patchOpenPoint(meeting.id, point.id, { a_verifier: false }), 'Point confirmé.')}
                />
              )}
            </article>
          ))
        )}
      </section>
    </div>
  );
};
