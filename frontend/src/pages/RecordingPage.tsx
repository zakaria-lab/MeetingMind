import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api, Recording, RecordingStatus, TranscriptSegment } from '../api';
import { formatDateFr, formatTimestamp } from '../dates';
import { BUSY_STATUSES, STATUS_LABELS } from '../recording/status';
import { useConfirm, useToast } from '../components/ui/feedback';
import { Icon } from '../components/ui/Icon';
import { Alert, Badge, Card, ErrorState, errorMessage, PageHeader, PageSkeleton } from '../components/ui/primitives';

const POLL_INTERVAL_MS = 3000;
const GENERIC_SPEAKER = /^Intervenant \d+$/;

const STEPS: { label: string; statuses: RecordingStatus[] }[] = [
  { label: 'Envoi', statuses: ['enregistrement'] },
  { label: 'Transcription', statuses: ['en_attente', 'transcription'] },
  { label: 'Relecture', statuses: ['relecture'] },
  { label: 'Analyse', statuses: ['analyse'] },
  { label: 'Compte rendu', statuses: ['termine'] },
];

/** Étapes du traitement : faites, en cours (animée), en attente d'action, en erreur. */
const Stepper: React.FC<{ statut: RecordingStatus }> = ({ statut }) => {
  const current = statut === 'erreur' ? 1 : STEPS.findIndex((step) => step.statuses.includes(statut));
  const working = BUSY_STATUSES.includes(statut);
  return (
    <ol className="stepper" aria-label="Étapes du traitement">
      {STEPS.map((step, index) => {
        let state = index < current ? 'done' : 'todo';
        if (index === current) state = statut === 'erreur' ? 'error' : working ? 'current' : statut === 'termine' ? 'done' : 'idle';
        return (
          <li key={step.label} className={`step step--${state}`} aria-current={index === current ? 'step' : undefined}>
            <span className="step__bar" />
            <span className="step__label">
              {state === 'done' && <Icon name="check" size={12} strokeWidth={2.5} />}
              {state === 'error' && <Icon name="alert" size={12} strokeWidth={2.25} />}
              {step.label}
            </span>
          </li>
        );
      })}
    </ol>
  );
};

/** Segment éditable : intervenant (liste) et texte (enregistré à la sortie du champ). */
const SegmentRow: React.FC<{
  segment: TranscriptSegment;
  speakers: string[];
  editable: boolean;
  onSave: (segment: TranscriptSegment, data: { texte?: string; locuteur?: string }) => Promise<void>;
}> = ({ segment, speakers, editable, onSave }) => {
  const [texte, setTexte] = useState<string>(segment.texte);
  const [saving, setSaving] = useState<boolean>(false);
  useEffect(() => setTexte(segment.texte), [segment.texte]);
  const time = formatTimestamp(segment.debut);

  const save = async (data: { texte?: string; locuteur?: string }) => {
    setSaving(true);
    try {
      await onSave(segment, data);
    } finally {
      setSaving(false);
    }
  };

  return (
    <li className={`segment ${GENERIC_SPEAKER.test(segment.locuteur) ? 'segment--unnamed' : ''}`}>
      <span className="segment__time">{time}</span>
      {editable ? (
        <select
          className="select"
          value={segment.locuteur}
          disabled={saving}
          aria-label={`Intervenant du segment à ${time}`}
          onChange={(e) => void save({ locuteur: e.target.value })}
        >
          {speakers.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      ) : (
        <span className="segment__speaker-static">{segment.locuteur}</span>
      )}
      {editable ? (
        <textarea
          className="textarea"
          value={texte}
          rows={Math.max(1, Math.ceil(texte.length / 85))}
          disabled={saving}
          aria-label={`Texte du segment à ${time}`}
          onChange={(e) => setTexte(e.target.value)}
          onBlur={() => {
            if (texte.trim() && texte !== segment.texte) void save({ texte });
            else setTexte(segment.texte);
          }}
        />
      ) : (
        <span className="segment__text-static">{segment.texte}</span>
      )}
    </li>
  );
};

/**
 * Suivi d'un enregistrement : étapes (relues automatiquement), relecture de la
 * transcription, noms des intervenants, lancement de l'analyse.
 */
export const RecordingPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const recordingId = Number(id);
  const navigate = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();
  const [recording, setRecording] = useState<Recording | null>(null);
  const [segments, setSegments] = useState<TranscriptSegment[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [renameTo, setRenameTo] = useState<string>('');
  const [newSpeaker, setNewSpeaker] = useState<string>('');
  const [extraSpeakers, setExtraSpeakers] = useState<string[]>([]);
  const [reviewed, setReviewed] = useState<boolean>(false);
  const [busy, setBusy] = useState<boolean>(false);

  const load = useCallback(async () => {
    const rec = await api.getRecording(recordingId);
    setRecording(rec);
    if (['relecture', 'analyse', 'termine'].includes(rec.statut)) setSegments(await api.getSegments(recordingId));
    return rec;
  }, [recordingId]);

  useEffect(() => {
    if (!Number.isInteger(recordingId)) {
      setLoadError('Identifiant invalide.');
      return;
    }
    load().catch((err) => setLoadError(errorMessage(err, "Impossible de charger l'enregistrement.")));
  }, [load, recordingId]);

  const busyOnServer = recording !== null && BUSY_STATUSES.includes(recording.statut);
  useEffect(() => {
    if (!busyOnServer) return undefined;
    const timer = window.setInterval(() => {
      load().catch(() => undefined); // nouvel essai au tour suivant
    }, POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [busyOnServer, load]);

  const speakers = useMemo(() => {
    const names = new Set(segments.map((s) => s.locuteur));
    extraSpeakers.forEach((name) => names.add(name));
    return Array.from(names).sort((a, b) => a.localeCompare(b, 'fr'));
  }, [segments, extraSpeakers]);
  const segmentCount = (name: string) => segments.filter((s) => s.locuteur === name).length;
  const unnamed = speakers.filter((name) => GENERIC_SPEAKER.test(name) && segmentCount(name) > 0);

  const act = async (action: () => Promise<unknown>, success?: string) => {
    setBusy(true);
    try {
      await action();
      await load();
      if (success) toast.success(success);
    } catch (err) {
      toast.error(errorMessage(err, 'Action impossible.'));
    } finally {
      setBusy(false);
    }
  };

  const saveSegment = async (segment: TranscriptSegment, data: { texte?: string; locuteur?: string }) => {
    try {
      const updated = await api.patchSegment(recordingId, segment.id, data);
      setSegments((list) => list.map((s) => (s.id === updated.id ? updated : s)));
    } catch (err) {
      toast.error(errorMessage(err, 'Modification impossible.'));
    }
  };

  const rename = (event: React.FormEvent) => {
    event.preventDefault();
    const nouveau = renameTo.trim();
    const ancien = renaming;
    if (!ancien || !nouveau || nouveau.includes(':')) return;
    void act(async () => {
      const count = await api.renameSpeaker(recordingId, ancien, nouveau);
      toast.success(`${count} segment${count > 1 ? 's' : ''} attribué${count > 1 ? 's' : ''} à ${nouveau}.`);
      setRenaming(null);
      setRenameTo('');
    });
  };

  const addSpeaker = (event: React.FormEvent) => {
    event.preventDefault();
    const name = newSpeaker.trim();
    if (!name || name.includes(':')) return;
    setExtraSpeakers((list) => (list.includes(name) ? list : [...list, name]));
    setNewSpeaker('');
    toast.info(`« ${name} » peut maintenant être choisi sur chaque segment.`);
  };

  const remove = async () => {
    const ok = await confirm({
      title: 'Supprimer cet enregistrement ?',
      message: 'La transcription et l’audio éventuel seront supprimés. Le compte rendu déjà créé est conservé.',
      confirmLabel: 'Supprimer',
      danger: true,
    });
    if (ok) {
      await act(async () => {
        await api.deleteRecording(recordingId);
        navigate('/record');
      });
    }
  };

  if (loadError) {
    return (
      <div className="page">
        <div className="card">
          <ErrorState message={loadError} />
        </div>
        <Link to="/record" className="link-btn">
          <Icon name="arrowLeft" size={14} /> Enregistrements
        </Link>
      </div>
    );
  }
  if (!recording) return <PageSkeleton label="Chargement de l'enregistrement" />;

  const inReview = recording.statut === 'relecture';

  return (
    <div className="page">
      <PageHeader
        eyebrow={
          <Link to="/record" className="link-btn">
            <Icon name="arrowLeft" size={14} /> Enregistrements
          </Link>
        }
        title={recording.titre}
        lead={
          <span className="row">
            <Badge tone={recording.statut === 'erreur' ? 'danger' : inReview ? 'warning' : recording.statut === 'termine' ? 'success' : 'accent'} dot>
              {STATUS_LABELS[recording.statut]}
            </Badge>
            <Badge icon="calendar">{formatDateFr(recording.date_reunion)}</Badge>
            {recording.duree_secondes !== null && <Badge icon="clock">{formatTimestamp(recording.duree_secondes)}</Badge>}
            {recording.audio_supprime && (
              <Badge tone="success" icon="check">
                Audio supprimé
              </Badge>
            )}
          </span>
        }
        actions={
          <button className="btn btn--ghost" onClick={() => void remove()} disabled={busy || busyOnServer}>
            <Icon name="trash" size={16} /> Supprimer
          </button>
        }
      />

      <Stepper statut={recording.statut} />

      {recording.statut === 'enregistrement' && (
        <Alert tone="warning" title="Enregistrement non terminé">
          {recording.nb_morceaux} morceau(x) reçu(s). Si l'onglet a été fermé pendant la réunion, les morceaux non envoyés sont perdus.{' '}
          <button className="link-btn" disabled={busy || recording.nb_morceaux === 0} onClick={() => void act(() => api.finishRecording(recordingId, null))}>
            Transcrire les morceaux reçus
          </button>
        </Alert>
      )}

      {busyOnServer && (
        <div className="card recorder" aria-live="polite" style={{ padding: 'var(--sp-8)' }}>
          <span className="spinner spinner--lg" aria-hidden="true" />
          <p className="strong">{recording.statut === 'analyse' ? 'Analyse du compte rendu…' : 'Transcription locale en cours…'}</p>
          <p className="muted text-sm">
            {recording.statut === 'analyse'
              ? 'Le texte relu est analysé, puis chaque citation est vérifiée par le code.'
              : 'Environ 0,7 fois la durée de la réunion. Cette page se met à jour seule : vous pouvez la quitter et revenir.'}
          </p>
        </div>
      )}

      {recording.statut === 'erreur' && (
        <Alert tone="danger" title="La transcription a échoué">
          {recording.message_erreur ?? 'Raison inconnue.'}{' '}
          {!recording.audio_supprime && (
            <button className="link-btn" disabled={busy} onClick={() => void act(() => api.retryRecording(recordingId), 'Transcription relancée.')}>
              Relancer la transcription
            </button>
          )}
        </Alert>
      )}

      {recording.statut === 'termine' && recording.meeting_id !== null && (
        <div className="card card--pad row row--between">
          <div className="stack" style={{ gap: 4 }}>
            <p className="strong">Le compte rendu est prêt</p>
            <p className="muted text-sm">Vérifiez-le, puis validez-le pour envoyer les tâches à l’agenda et aux responsables.</p>
          </div>
          <Link to={`/meetings/${recording.meeting_id}`} className="btn btn--primary">
            Ouvrir le compte rendu <Icon name="arrowRight" size={16} />
          </Link>
        </div>
      )}

      {inReview && recording.message_erreur && <Alert tone="danger">{recording.message_erreur}</Alert>}

      {inReview && (
        <Card
          title="Intervenants"
          icon="users"
          subtitle="La transcription ne distingue pas les voix : nommez chaque intervenant. Sans nom, une tâche n'aurait pas de responsable."
        >
          <div className="stack">
            <div className="speakers">
              {speakers.map((name) =>
                renaming === name ? (
                  <form key={name} className="row" onSubmit={rename}>
                    <label className="sr-only" htmlFor="rename-to">
                      Nouveau nom pour {name}
                    </label>
                    <input
                      id="rename-to"
                      className="input"
                      style={{ width: 200 }}
                      autoFocus
                      value={renameTo}
                      maxLength={100}
                      placeholder={`Nom de ${name}`}
                      onChange={(e) => setRenameTo(e.target.value)}
                    />
                    <button type="submit" className="btn btn--primary btn--sm" disabled={busy || !renameTo.trim() || renameTo.includes(':')}>
                      Renommer partout
                    </button>
                    <button type="button" className="btn btn--ghost btn--sm" onClick={() => setRenaming(null)}>
                      Annuler
                    </button>
                  </form>
                ) : (
                  <span key={name} className={`speaker-chip ${GENERIC_SPEAKER.test(name) ? 'speaker-chip--unnamed' : ''}`}>
                    <span className="avatar" aria-hidden="true">
                      {GENERIC_SPEAKER.test(name) ? '?' : name[0]?.toUpperCase()}
                    </span>
                    {name}
                    <span className="muted text-xs">{segmentCount(name)}</span>
                    {segmentCount(name) > 0 && (
                      <button
                        className="icon-btn"
                        style={{ width: 26, height: 26 }}
                        aria-label={`Renommer ${name}`}
                        onClick={() => {
                          setRenaming(name);
                          setRenameTo(GENERIC_SPEAKER.test(name) ? '' : name);
                        }}
                      >
                        <Icon name="edit" size={14} />
                      </button>
                    )}
                  </span>
                )
              )}
            </div>
            <form className="row" onSubmit={addSpeaker}>
              <label className="sr-only" htmlFor="new-speaker">
                Ajouter un participant
              </label>
              <input
                id="new-speaker"
                className="input"
                style={{ maxWidth: 260 }}
                value={newSpeaker}
                maxLength={100}
                placeholder="Ajouter un participant…"
                onChange={(e) => setNewSpeaker(e.target.value)}
              />
              <button type="submit" className="btn btn--secondary btn--sm" disabled={!newSpeaker.trim() || newSpeaker.includes(':')}>
                <Icon name="plus" size={14} strokeWidth={2} /> Ajouter
              </button>
            </form>
          </div>
        </Card>
      )}

      {segments.length > 0 && (
        <Card title="Transcription" icon="file" subtitle={inReview ? 'Corrigez le texte et choisissez l’intervenant de chaque segment.' : undefined} bodyless>
          <ol className="segments">
            {segments.map((segment) => (
              <SegmentRow key={segment.id} segment={segment} speakers={speakers} editable={inReview} onSave={saveSegment} />
            ))}
          </ol>
        </Card>
      )}

      {inReview && (
        <div className="card card--pad stack">
          {unnamed.length > 0 && <Alert tone="warning">Encore à nommer : {unnamed.join(', ')}.</Alert>}
          <label className="check">
            <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />
            <span>J'ai relu la transcription et attribué chaque segment au bon intervenant.</span>
          </label>
          <div className="form-actions">
            <button
              className="btn btn--primary btn--lg"
              disabled={busy || !reviewed || unnamed.length > 0}
              onClick={() => void act(() => api.analyzeRecording(recordingId), 'Analyse lancée.')}
            >
              <Icon name="sparkle" size={18} /> Créer le compte rendu
            </button>
            <span className="muted text-xs">Seul le texte relu est envoyé au modèle d'IA, jamais l'audio.</span>
          </div>
        </div>
      )}
    </div>
  );
};
