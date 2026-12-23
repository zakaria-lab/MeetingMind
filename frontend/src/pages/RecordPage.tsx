import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, Recording } from '../api';
import { formatDateFr, formatTimestamp, todayLocalISO } from '../dates';
import { STATUS_LABELS } from '../recording/status';
import {
  AudioSource,
  canCaptureTab,
  ChunkedRecorder,
  openAudioSource,
  pickMimeType,
  UploadState,
} from '../recording/recorder';
import { useConfirm } from '../components/ui/feedback';
import { Icon } from '../components/ui/Icon';
import { Alert, Badge, Card, EmptyState, errorMessage, PageHeader, SkeletonList } from '../components/ui/primitives';

type Phase = 'preparation' | 'enregistrement' | 'envoi';
const METER_BARS = 28;

/** Barres de niveau sonore (historique glissant des dernières mesures). */
const LevelMeter: React.FC<{ levels: number[] }> = ({ levels }) => (
  <div className="meter" role="img" aria-label="Niveau sonore">
    {levels.map((level, i) => (
      <span key={i} className="meter__bar" style={{ height: `${Math.max(8, level * 100)}%`, opacity: 0.35 + level * 0.65 }} />
    ))}
  </div>
);

const recordingTone = (statut: Recording['statut']) =>
  statut === 'erreur' ? 'danger' : statut === 'termine' ? 'success' : statut === 'relecture' ? 'warning' : 'accent';

/**
 * Enregistrement d'une réunion complète : consentement obligatoire, source
 * (micro ou onglet), niveau sonore, chronomètre, pause, puis envoi final et
 * redirection vers le suivi du traitement.
 */
export const RecordPage: React.FC = () => {
  const navigate = useNavigate();
  const confirm = useConfirm();
  const [titre, setTitre] = useState<string>('');
  const [dateReunion, setDateReunion] = useState<string>(todayLocalISO());
  const [source, setSource] = useState<AudioSource>('micro');
  const [consent, setConsent] = useState<boolean>(false);
  const [phase, setPhase] = useState<Phase>('preparation');
  const [starting, setStarting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [levels, setLevels] = useState<number[]>(() => Array(METER_BARS).fill(0));
  const [elapsed, setElapsed] = useState<number>(0);
  const [paused, setPaused] = useState<boolean>(false);
  const [upload, setUpload] = useState<UploadState>({ sent: 0, pending: 0, lastError: null });
  const [sourceLost, setSourceLost] = useState<boolean>(false);
  const [history, setHistory] = useState<Recording[] | null>(null);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const recorderRef = useRef<ChunkedRecorder | null>(null);
  const recordingIdRef = useRef<number | null>(null);
  const lastLevelAt = useRef<number>(0);
  const mimeType = pickMimeType();
  const tabCapture = canCaptureTab();

  useEffect(() => {
    api
      .getRecordings()
      .then(setHistory)
      .catch((err) => setHistoryError(errorMessage(err, 'Historique indisponible.')));
  }, []);

  useEffect(() => {
    if (phase !== 'enregistrement') return undefined;
    const timer = window.setInterval(() => setElapsed(recorderRef.current?.elapsedSeconds() ?? 0), 500);
    return () => window.clearInterval(timer);
  }, [phase]);

  // Avertit avant de quitter la page pendant un enregistrement.
  useEffect(() => {
    if (phase === 'preparation') return undefined;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [phase]);

  // Libère le micro si l'utilisateur quitte l'écran.
  useEffect(() => () => recorderRef.current?.cancel(), []);

  /** Niveau reçu à chaque image : historique mis à jour environ 12 fois par seconde. */
  const onLevel = (level: number) => {
    const now = performance.now();
    if (now - lastLevelAt.current < 80) return;
    lastLevelAt.current = now;
    setLevels((list) => [...list.slice(1), level]);
  };

  const start = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!mimeType) {
      setError("Ce navigateur ne sait pas enregistrer l'audio (MediaRecorder absent).");
      return;
    }
    if (!consent) {
      setError("Cochez la case de consentement avant d'enregistrer.");
      return;
    }
    setStarting(true);
    let stream: MediaStream | null = null;
    try {
      stream = await openAudioSource(source);
      const recording = await api.createRecording({ titre: titre.trim(), date_reunion: dateReunion, consentement: consent, mime_type: mimeType });
      recordingIdRef.current = recording.id;
      const recorder = new ChunkedRecorder(recording.id, mimeType, stream, {
        onLevel,
        onUpload: setUpload,
        onSourceEnded: () => setSourceLost(true),
      });
      recorderRef.current = recorder;
      recorder.start();
      setPhase('enregistrement');
    } catch (err) {
      stream?.getTracks().forEach((track) => track.stop());
      setError(errorMessage(err, "Impossible de démarrer l'enregistrement."));
    } finally {
      setStarting(false);
    }
  };

  const togglePause = () => {
    const recorder = recorderRef.current;
    if (!recorder) return;
    if (recorder.isPaused) recorder.resume();
    else recorder.pause();
    setPaused(recorder.isPaused);
  };

  const stop = async () => {
    const recorder = recorderRef.current;
    const id = recordingIdRef.current;
    if (!recorder || id === null) return;
    const ok = await confirm({
      title: "Terminer l'enregistrement ?",
      message: 'La transcription démarrera sur cette machine. Vous ne pourrez plus ajouter de son à cet enregistrement.',
      confirmLabel: 'Terminer et transcrire',
    });
    if (!ok) return;
    setPhase('envoi');
    setError(null);
    try {
      await recorder.stopAndFinish();
      recorderRef.current = null;
      navigate(`/recordings/${id}`);
    } catch (err) {
      setError(errorMessage(err, "Échec de l'envoi final."));
    }
  };

  const retryFinish = async () => {
    const id = recordingIdRef.current;
    if (id === null) return;
    setError(null);
    try {
      await api.finishRecording(id, Math.round(elapsed * 10) / 10);
      navigate(`/recordings/${id}`);
    } catch (err) {
      setError(errorMessage(err, 'Échec : vérifiez la connexion et réessayez.'));
    }
  };

  if (phase !== 'preparation') {
    const sending = phase === 'envoi';
    return (
      <div className="page page--narrow">
        <PageHeader eyebrow={formatDateFr(dateReunion)} title={titre} />
        <section className="card recorder" aria-live="polite">
          <span className={`recorder__pulse ${paused || sending ? 'is-paused' : ''}`} aria-hidden="true">
            <Icon name={sending ? 'upload' : paused ? 'pause' : 'mic'} size={36} strokeWidth={2} />
          </span>
          <div>
            <p className="recorder__time" aria-label={`Durée enregistrée : ${formatTimestamp(elapsed) || '0:00'}`}>
              {formatTimestamp(elapsed) || '0:00'}
            </p>
            <p className="muted text-sm" style={{ marginTop: 8 }}>
              {sending ? 'Envoi des derniers morceaux…' : paused ? 'En pause' : 'Enregistrement en cours'}
            </p>
          </div>
          <LevelMeter levels={levels} />
          <div className="recorder__status">
            <Badge tone="success" icon="check">
              {upload.sent} morceau{upload.sent > 1 ? 'x' : ''} envoyé{upload.sent > 1 ? 's' : ''}
            </Badge>
            {upload.pending > 0 && <Badge tone="accent">{upload.pending} en attente</Badge>}
            <Badge icon="info">Audio supprimé après transcription</Badge>
          </div>
          {upload.lastError && <Alert tone="warning">{upload.lastError}</Alert>}
          {sourceLost && !sending && (
            <Alert tone="warning" title="La source audio s'est arrêtée">
              Partage interrompu ou micro débranché. Terminez l'enregistrement : ce qui a été capté est conservé.
            </Alert>
          )}
          {error && (
            <Alert tone="danger" title="Envoi incomplet">
              {error}
            </Alert>
          )}
          <div className="form-actions" style={{ justifyContent: 'center' }}>
            {!sending && (
              <>
                <button className="btn btn--secondary btn--lg" onClick={togglePause}>
                  <Icon name={paused ? 'play' : 'pause'} size={18} /> {paused ? 'Reprendre' : 'Pause'}
                </button>
                <button className="btn btn--primary btn--lg" onClick={() => void stop()}>
                  <Icon name="stop" size={16} /> Terminer
                </button>
              </>
            )}
            {sending && error && (
              <button className="btn btn--primary btn--lg" onClick={() => void retryFinish()}>
                <Icon name="refresh" size={16} /> Réessayer
              </button>
            )}
            {sending && !error && <span className="spinner spinner--lg" role="status" aria-label="Envoi en cours" />}
          </div>
          <p className="muted text-xs">Gardez cet onglet ouvert : l’audio part toutes les 10 secondes et l’envoi reprend seul après une coupure réseau.</p>
        </section>
      </div>
    );
  }

  return (
    <div className="page page--narrow">
      <PageHeader
        title={
          <>
            Enregistrer <span className="accent">une réunion</span>
          </>
        }
        lead="L'audio est transcrit sur cette machine avec Whisper, puis supprimé. Vous relisez la transcription et nommez les intervenants avant l'analyse."
      />

      <form className="card card--pad form" onSubmit={(e) => void start(e)}>
        <div className="form-grid">
          <div className="field">
            <label className="label" htmlFor="rec-titre">
              Titre <span className="req">*</span>
            </label>
            <input
              id="rec-titre"
              className="input"
              value={titre}
              placeholder="ex. Comité de pilotage"
              onChange={(e) => setTitre(e.target.value)}
              required
              maxLength={200}
            />
          </div>
          <div className="field">
            <label className="label" htmlFor="rec-date">
              Date de la réunion <span className="req">*</span>
            </label>
            <input id="rec-date" type="date" className="input" value={dateReunion} onChange={(e) => setDateReunion(e.target.value)} required />
          </div>
        </div>

        <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="label" style={{ marginBottom: 'var(--sp-2)' }}>
            Source du son
          </legend>
          <div className="choice-cards">
            <label className="choice-card">
              <input type="radio" name="source" checked={source === 'micro'} onChange={() => setSource('micro')} />
              <span>
                <span className="choice-card__title">Micro</span>
                <br />
                <span className="choice-card__text">Réunion en salle, ordinateur ou téléphone.</span>
              </span>
            </label>
            <label className="choice-card">
              <input type="radio" name="source" checked={source === 'onglet'} onChange={() => setSource('onglet')} disabled={!tabCapture} />
              <span>
                <span className="choice-card__title">Audio d'un onglet</span>
                <br />
                <span className="choice-card__text">
                  {tabCapture
                    ? "Réunion en ligne. Chrome ou Edge : cochez « Partager l'audio de l'onglet ». Votre micro n'est pas capté."
                    : 'Indisponible sur ce navigateur (ordinateur, Chrome ou Edge uniquement).'}
                </span>
              </span>
            </label>
          </div>
        </fieldset>

        <label className="check check--box check--consent">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} required />
          <span>
            <strong>Tous les participants ont été informés de l'enregistrement</strong> <span className="req">*</span>
            <br />
            <span className="text-xs">Obligatoire. L'audio ne quitte pas cette machine et il est supprimé après la transcription.</span>
          </span>
        </label>

        {!mimeType && <Alert tone="danger">Ce navigateur ne permet pas l'enregistrement audio.</Alert>}
        {error && <Alert tone="danger">{error}</Alert>}

        <div className="form-actions">
          <button type="submit" className="btn btn--primary btn--lg" disabled={!consent || !titre.trim() || !mimeType || starting}>
            {starting ? <span className="spinner" aria-hidden="true" /> : <Icon name="mic" size={18} strokeWidth={2} />}
            Démarrer l'enregistrement
          </button>
          <Link to="/import" className="btn btn--ghost">
            J'ai déjà une transcription
          </Link>
        </div>
      </form>

      <Card title="Enregistrements récents" icon="wave" bodyless>
        {historyError ? (
          <Alert tone="danger">{historyError}</Alert>
        ) : history === null ? (
          <SkeletonList rows={2} label="Chargement des enregistrements" />
        ) : history.length === 0 ? (
          <EmptyState compact art="mic" title="Aucun enregistrement" text="Vos enregistrements apparaîtront ici, avec leur état de traitement." />
        ) : (
          <div className="list">
            {history.map((rec) => (
              <Link key={rec.id} to={`/recordings/${rec.id}`} className="list-item">
                <span className="list-item__icon">
                  <Icon name="wave" size={18} />
                </span>
                <span className="list-item__main">
                  <span className="list-item__title">{rec.titre}</span>
                  <span className="list-item__meta">
                    <span>{formatDateFr(rec.date_reunion)}</span>
                    {rec.duree_secondes !== null && <span>{formatTimestamp(rec.duree_secondes)}</span>}
                  </span>
                </span>
                <Badge tone={recordingTone(rec.statut)} dot>
                  {STATUS_LABELS[rec.statut]}
                </Badge>
              </Link>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
};
