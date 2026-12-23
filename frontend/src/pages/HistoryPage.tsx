import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, MeetingSummary } from '../api';
import { formatDateFr, formatDateTimeFr } from '../dates';
import { Icon } from '../components/ui/Icon';
import {
  Badge,
  EmptyState,
  ErrorState,
  errorMessage,
  MeetingStatusBadge,
  PageHeader,
  SkeletonList,
} from '../components/ui/primitives';

type StatusFilter = 'tous' | 'brouillon' | 'valide';

/** Historique des réunions : recherche, filtre par statut, origine et envoi n8n. */
export const HistoryPage: React.FC = () => {
  const [meetings, setMeetings] = useState<MeetingSummary[] | null>(null);
  const [query, setQuery] = useState<string>('');
  const [appliedQuery, setAppliedQuery] = useState<string>('');
  const [status, setStatus] = useState<StatusFilter>('tous');
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (q: string) => {
    setMeetings(null);
    setError(null);
    try {
      setMeetings(await api.getMeetings(q || undefined));
      setAppliedQuery(q);
    } catch (err) {
      setError(errorMessage(err, 'Impossible de charger les réunions.'));
    }
  }, []);

  useEffect(() => {
    void load('');
  }, [load]);

  // Recherche au fil de la saisie (après une courte pause).
  useEffect(() => {
    if (query === appliedQuery) return undefined;
    const timer = window.setTimeout(() => void load(query.trim()), 350);
    return () => window.clearTimeout(timer);
  }, [query, appliedQuery, load]);

  const visible = (meetings ?? []).filter((m) => status === 'tous' || m.statut === status);

  return (
    <div className="page">
      <PageHeader
        title="Réunions"
        lead="Tous les comptes rendus, importés ou enregistrés, avec leur statut de validation."
        actions={
          <Link to="/record" className="btn btn--primary">
            <Icon name="plus" size={16} strokeWidth={2} /> Nouvelle réunion
          </Link>
        }
      />

      <div className="row" role="search">
        <label className="search">
          <span className="sr-only">Rechercher une réunion</span>
          <Icon name="search" size={16} />
          <input
            type="search"
            className="input input--search"
            placeholder="Rechercher par titre…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <div className="segmented" role="group" aria-label="Filtrer par statut">
          {(['tous', 'brouillon', 'valide'] as StatusFilter[]).map((value) => (
            <button key={value} type="button" aria-pressed={status === value} onClick={() => setStatus(value)}>
              {value === 'tous' ? 'Toutes' : value === 'brouillon' ? 'Brouillons' : 'Validées'}
            </button>
          ))}
        </div>
      </div>

      <section className="card" aria-label="Liste des réunions">
        {error ? (
          <ErrorState message={error} onRetry={() => void load(query.trim())} />
        ) : meetings === null ? (
          <SkeletonList rows={5} label="Chargement des réunions" />
        ) : visible.length === 0 ? (
          appliedQuery || status !== 'tous' ? (
            <EmptyState
              art="search"
              title="Aucun résultat"
              text={appliedQuery ? `Aucune réunion ne correspond à « ${appliedQuery} ».` : 'Aucune réunion avec ce statut.'}
              action={
                <button
                  className="btn btn--secondary"
                  onClick={() => {
                    setQuery('');
                    setStatus('tous');
                  }}
                >
                  Effacer les filtres
                </button>
              }
            />
          ) : (
            <EmptyState
              art="meetings"
              title="Aucune réunion pour le moment"
              text="Enregistrez une réunion en direct ou importez une transcription (.txt) pour obtenir votre premier compte rendu."
              action={
                <div className="row">
                  <Link to="/record" className="btn btn--primary">
                    <Icon name="mic" size={16} /> Enregistrer
                  </Link>
                  <Link to="/import" className="btn btn--secondary">
                    <Icon name="upload" size={16} /> Importer
                  </Link>
                </div>
              }
            />
          )
        ) : (
          <div className="list">
            {visible.map((m) => (
              <Link key={m.id} to={`/meetings/${m.id}`} className="list-item">
                <span className="list-item__icon">
                  <Icon name={m.origine === 'enregistrement' ? 'mic' : 'file'} size={18} />
                </span>
                <span className="list-item__main">
                  <span className="list-item__title">{m.titre}</span>
                  <span className="list-item__meta">
                    <span>
                      <Icon name="calendar" size={13} /> {formatDateFr(m.date_reunion)}
                    </span>
                    <span>{m.origine === 'enregistrement' ? 'Enregistrement' : 'Transcription importée'}</span>
                    <span>Créée le {formatDateTimeFr(m.created_at)}</span>
                  </span>
                </span>
                <span className="list-item__side">
                  {m.envoi_n8n_statut === 'envoye' && (
                    <Badge tone="accent" icon="send">
                      Agenda
                    </Badge>
                  )}
                  {m.envoi_n8n_statut === 'echec' && (
                    <Badge tone="danger" icon="alert">
                      Envoi échoué
                    </Badge>
                  )}
                  <MeetingStatusBadge statut={m.statut} />
                </span>
                <Icon name="chevronRight" size={16} className="muted" />
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
