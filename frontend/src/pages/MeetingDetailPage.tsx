import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { api, ApiError, MeetingDetail } from '../api';
import { formatDateFr, formatDateTimeFr } from '../dates';
import { DecisionsPanel } from '../components/meeting/DecisionsPanel';
import { PointsPanel } from '../components/meeting/PointsPanel';
import { TasksPanel } from '../components/meeting/TasksPanel';
import { useToast } from '../components/ui/feedback';
import { Icon } from '../components/ui/Icon';
import {
  Alert,
  Badge,
  Card,
  ErrorState,
  errorMessage,
  MeetingStatusBadge,
  PageHeader,
  PageSkeleton,
} from '../components/ui/primitives';
import { TabDef, TabPanel, Tabs } from '../components/ui/Tabs';

/** Délai avant de relire le statut d'envoi n8n (envoi en tâche de fond côté serveur). */
const N8N_REFRESH_DELAY_MS = 2500;

type TabKey = 'resume' | 'points' | 'decisions' | 'taches' | 'transcription';
const TAB_KEYS: TabKey[] = ['resume', 'points', 'decisions', 'taches', 'transcription'];

/** Transcription affichée ligne à ligne, nom du locuteur mis en évidence. */
const Transcript: React.FC<{ text: string }> = ({ text }) => (
  <div className="transcript" id="transcription">
    {text.split('\n').map((line, index) => {
      const match = /^([^:]{1,60}) : (.*)$/.exec(line);
      return (
        <span key={index} className="transcript-line">
          {match ? (
            <>
              <span className="transcript-line__speaker">{match[1]} :</span> {match[2]}
            </>
          ) : (
            line || '\u00a0'
          )}
        </span>
      );
    })}
  </div>
);

/** Résumé éditable et aperçu du compte rendu. */
const SummaryPanel: React.FC<{ meeting: MeetingDetail; onSaved: (m: MeetingDetail) => void; goTo: (tab: TabKey) => void }> = ({
  meeting,
  onSaved,
  goTo,
}) => {
  const toast = useToast();
  const [editing, setEditing] = useState<boolean>(false);
  const [text, setText] = useState<string>(meeting.resume ?? '');
  const [saving, setSaving] = useState<boolean>(false);

  const save = async () => {
    setSaving(true);
    try {
      onSaved(await api.patchMeeting(meeting.id, { resume: text }));
      setEditing(false);
      toast.success('Résumé mis à jour.');
    } catch (err) {
      toast.error(errorMessage(err, 'Échec de la sauvegarde du résumé.'));
    } finally {
      setSaving(false);
    }
  };

  const overview: { tab: TabKey; label: string; count: number; flagged: number }[] = [
    { tab: 'points', label: 'Points discutés', count: meeting.points_discutes.length, flagged: meeting.points_discutes.filter((p) => p.a_verifier).length },
    { tab: 'decisions', label: 'Décisions', count: meeting.decisions.length, flagged: meeting.decisions.filter((d) => d.a_verifier).length },
    { tab: 'taches', label: 'Tâches', count: meeting.tasks.length, flagged: meeting.tasks.filter((t) => t.a_verifier).length },
    { tab: 'points', label: 'Points ouverts', count: meeting.points_ouverts.length, flagged: meeting.points_ouverts.filter((p) => p.a_verifier).length },
  ];

  return (
    <div className="stack" style={{ gap: 'var(--sp-6)' }}>
      <Card
        title="Résumé"
        icon="sparkle"
        actions={
          !editing && (
            <button
              className="btn btn--secondary btn--sm"
              onClick={() => {
                setText(meeting.resume ?? '');
                setEditing(true);
              }}
            >
              <Icon name="edit" size={14} /> Modifier
            </button>
          )
        }
      >
        {editing ? (
          <div className="stack">
            <label className="sr-only" htmlFor="resume-text">
              Résumé
            </label>
            <textarea id="resume-text" className="textarea" rows={6} value={text} onChange={(e) => setText(e.target.value)} disabled={saving} />
            <div className="form-actions">
              <button className="btn btn--primary btn--sm" onClick={() => void save()} disabled={saving}>
                Enregistrer
              </button>
              <button className="btn btn--ghost btn--sm" onClick={() => setEditing(false)} disabled={saving}>
                Annuler
              </button>
            </div>
          </div>
        ) : meeting.resume ? (
          <p className="resume">{meeting.resume}</p>
        ) : (
          <p className="muted">Aucun résumé.</p>
        )}
      </Card>

      <div className="grid grid--stats">
        {overview.map((entry) => (
          <button key={entry.label} type="button" className="card card--interactive stat" style={{ textAlign: 'left' }} onClick={() => goTo(entry.tab)}>
            <span className="stat__label">{entry.label}</span>
            <span className="stat__value">{entry.count}</span>
            {entry.flagged > 0 ? (
              <Badge tone="warning" icon="alert">
                {entry.flagged} à vérifier
              </Badge>
            ) : (
              <span className="muted text-xs">Tout est vérifié</span>
            )}
          </button>
        ))}
      </div>
    </div>
  );
};

/**
 * Compte rendu d'une réunion : vérification des éléments (citation, motif),
 * validation, puis envoi vers l'agenda et les e-mails (n8n).
 */
export const MeetingDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const meetingId = Number(id);
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get('onglet') as TabKey | null;
  const tab: TabKey = tabParam && TAB_KEYS.includes(tabParam) ? tabParam : 'resume';

  const [meeting, setMeeting] = useState<MeetingDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [n8nActive, setN8nActive] = useState<boolean>(false);
  const [validating, setValidating] = useState<boolean>(false);
  const [resending, setResending] = useState<boolean>(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!Number.isInteger(meetingId)) {
      setError('Identifiant de réunion invalide.');
      return;
    }
    setError(null);
    try {
      setMeeting(await api.getMeeting(meetingId));
    } catch (err) {
      setError(errorMessage(err, 'Impossible de charger le compte rendu.'));
    }
  }, [meetingId]);

  useEffect(() => {
    setMeeting(null);
    void load();
  }, [load]);

  useEffect(() => {
    api
      .getN8nStatus()
      .then((status) => setN8nActive(status.actif))
      .catch(() => setN8nActive(false));
  }, []);

  /** Relit la réunion après une action (sans écran de chargement). */
  const refresh = useCallback(async () => {
    try {
      setMeeting(await api.getMeeting(meetingId));
      setValidationError(null);
    } catch {
      // L'erreur éventuelle apparaîtra au prochain chargement complet.
    }
  }, [meetingId]);

  const setTab = (next: TabKey) => setSearchParams(next === 'resume' ? {} : { onglet: next }, { replace: true });

  const validate = async () => {
    if (!meeting) return;
    setValidating(true);
    setValidationError(null);
    try {
      setMeeting(await api.validateMeeting(meeting.id));
      toast.success(n8nActive ? 'Compte rendu validé : envoi vers l’agenda et les e-mails…' : 'Compte rendu validé.');
      if (n8nActive) window.setTimeout(() => void refresh(), N8N_REFRESH_DELAY_MS);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setValidationError(err.message);
      } else {
        toast.error(errorMessage(err, 'Erreur lors de la validation.'));
      }
    } finally {
      setValidating(false);
    }
  };

  const resend = async () => {
    if (!meeting) return;
    setResending(true);
    try {
      const updated = await api.resendMeeting(meeting.id);
      setMeeting(updated);
      if (updated.envoi_n8n_statut === 'envoye') toast.success('Tâches renvoyées vers l’agenda et les e-mails.');
      else toast.error(`Échec de l’envoi vers n8n : ${updated.envoi_n8n_erreur || 'raison inconnue'}.`);
    } catch (err) {
      toast.error(errorMessage(err, 'Échec du renvoi vers n8n.'));
    } finally {
      setResending(false);
    }
  };

  if (error) {
    return (
      <div className="page">
        <div className="card">
          <ErrorState message={error} onRetry={() => void load()} />
        </div>
        <Link to="/meetings" className="link-btn">
          <Icon name="arrowLeft" size={14} /> Retour aux réunions
        </Link>
      </div>
    );
  }
  if (!meeting) return <PageSkeleton label="Chargement du compte rendu" />;

  const flagged = {
    points: meeting.points_discutes.some((p) => p.a_verifier) || meeting.points_ouverts.some((p) => p.a_verifier),
    decisions: meeting.decisions.some((d) => d.a_verifier),
    taches: meeting.tasks.some((t) => t.a_verifier),
  };
  const toVerify =
    [...meeting.decisions, ...meeting.tasks, ...meeting.points_discutes, ...meeting.points_ouverts].filter((item) => item.a_verifier).length;
  const showPoints = meeting.origine === 'enregistrement' || meeting.points_discutes.length + meeting.points_ouverts.length > 0;

  const tabs: TabDef<TabKey>[] = [
    { key: 'resume', label: 'Résumé' },
    ...(showPoints
      ? [{ key: 'points' as TabKey, label: 'Points discutés', count: meeting.points_discutes.length + meeting.points_ouverts.length, flagged: flagged.points }]
      : []),
    { key: 'decisions', label: 'Décisions', count: meeting.decisions.length, flagged: flagged.decisions },
    { key: 'taches', label: 'Tâches', count: meeting.tasks.length, flagged: flagged.taches },
    { key: 'transcription', label: 'Transcription' },
  ];
  const activeTab = tabs.some((t) => t.key === tab) ? tab : 'resume';

  return (
    <div className="page">
      <PageHeader
        eyebrow={
          <Link to="/meetings" className="link-btn">
            <Icon name="arrowLeft" size={14} /> Réunions
          </Link>
        }
        title={meeting.titre}
        lead={
          <span className="row">
            <MeetingStatusBadge statut={meeting.statut} />
            <Badge icon="calendar">{formatDateFr(meeting.date_reunion)}</Badge>
            <Badge icon={meeting.origine === 'enregistrement' ? 'mic' : 'file'}>
              {meeting.origine === 'enregistrement' ? 'Enregistrement' : 'Transcription importée'}
            </Badge>
            {toVerify > 0 && (
              <Badge tone="warning" icon="alert">
                {toVerify} élément{toVerify > 1 ? 's' : ''} à vérifier
              </Badge>
            )}
          </span>
        }
        actions={
          meeting.statut !== 'valide' && (
            <button className="btn btn--primary" onClick={() => void validate()} disabled={validating}>
              {validating ? <span className="spinner" aria-hidden="true" /> : <Icon name="check" size={16} strokeWidth={2.25} />}
              Valider le compte rendu
            </button>
          )
        }
      />

      {validationError && (
        <Alert tone="warning" title="Validation impossible">
          {validationError} Confirmez ou corrigez les éléments signalés (pastille orange sur les onglets).
        </Alert>
      )}

      {meeting.statut === 'valide' && n8nActive && (
        <Card
          title="Agenda et e-mails"
          icon="send"
          actions={
            <button className="btn btn--secondary btn--sm" onClick={() => void resend()} disabled={resending}>
              <Icon name="refresh" size={14} /> {resending ? 'Envoi…' : 'Renvoyer'}
            </button>
          }
        >
          <div aria-live="polite">
            {meeting.envoi_n8n_statut === 'envoye' && (
              <p className="text-sm">
                <Badge tone="success" icon="check">
                  Envoyé
                </Badge>{' '}
                le {formatDateTimeFr(meeting.envoi_n8n_date)}. Après une modification des tâches, renvoyez pour mettre l’agenda à jour (les
                événements existants sont modifiés, sans doublon).
              </p>
            )}
            {meeting.envoi_n8n_statut === 'echec' && (
              <p className="text-sm">
                <Badge tone="danger" icon="alert">
                  Échec
                </Badge>{' '}
                le {formatDateTimeFr(meeting.envoi_n8n_date)} : {meeting.envoi_n8n_erreur}. Vérifiez que n8n est lancé
                (http://localhost:5678) et que le workflow est actif, puis renvoyez.
              </p>
            )}
            {meeting.envoi_n8n_statut === null && <p className="muted text-sm">Envoi en cours…</p>}
          </div>
        </Card>
      )}

      <Tabs tabs={tabs} active={activeTab} onChange={setTab} label="Sections du compte rendu" idPrefix="meeting" />

      <TabPanel idPrefix="meeting" tabKey={activeTab}>
        {activeTab === 'resume' && <SummaryPanel meeting={meeting} onSaved={setMeeting} goTo={setTab} />}
        {activeTab === 'points' && <PointsPanel meeting={meeting} onChanged={refresh} />}
        {activeTab === 'decisions' && <DecisionsPanel meeting={meeting} onChanged={refresh} />}
        {activeTab === 'taches' && <TasksPanel meeting={meeting} onChanged={refresh} />}
        {activeTab === 'transcription' && (
          <Card title="Transcription" icon="file" subtitle="Texte analysé, tel qu'il a été envoyé au modèle (lecture seule).">
            <Transcript text={meeting.transcription} />
          </Card>
        )}
      </TabPanel>
    </div>
  );
};
