import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, ApiError } from '../api';
import { todayLocalISO } from '../dates';
import { Icon } from '../components/ui/Icon';
import { Alert, PageHeader } from '../components/ui/primitives';

const MAX_SIZE = 1024 * 1024;

/** Message d'erreur adapté au code HTTP renvoyé par l'import. */
function importError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 400) return `Fichier refusé : ${err.message} Il doit être en UTF-8, non vide et faire moins de 1 Mo.`;
    if (err.status === 502) return `L'analyse par l'IA a échoué : ${err.message} Réessayez dans un moment.`;
    return err.message;
  }
  return 'Le serveur est injoignable. Vérifiez que l’API est lancée.';
}

/**
 * Import d'une transcription (.txt, format « Nom : texte ») et analyse :
 * le compte rendu est créé en brouillon, à vérifier avant validation.
 */
export const ImportPage: React.FC = () => {
  const navigate = useNavigate();
  const [titre, setTitre] = useState<string>('');
  const [dateReunion, setDateReunion] = useState<string>(todayLocalISO());
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const pickFile = (candidate: File | undefined) => {
    setError(null);
    if (!candidate) return;
    if (!candidate.name.toLowerCase().endsWith('.txt')) {
      setError('Seuls les fichiers .txt sont acceptés.');
      return;
    }
    if (candidate.size > MAX_SIZE) {
      setError('Le fichier dépasse 1 Mo.');
      return;
    }
    setFile(candidate);
    if (!titre.trim()) setTitre(candidate.name.replace(/\.txt$/i, '').replace(/[_-]+/g, ' '));
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!titre.trim() || !dateReunion || !file) {
      setError('Renseignez le titre, la date et le fichier de transcription.');
      return;
    }
    setLoading(true);
    try {
      const meeting = await api.createMeeting(titre.trim(), dateReunion, file);
      navigate(`/meetings/${meeting.id}`);
    } catch (err) {
      setError(importError(err));
      setLoading(false);
    }
  };

  return (
    <div className="page page--narrow">
      <PageHeader
        eyebrow={
          <Link to="/" className="link-btn">
            <Icon name="arrowLeft" size={14} /> Tableau de bord
          </Link>
        }
        title="Importer une transcription"
        lead="Un fichier texte avec une réplique par ligne, au format « Nom : texte ». L'IA en tire le résumé, les décisions et les tâches, chacun avec sa citation."
      />

      <form className="card card--pad form" onSubmit={(e) => void handleSubmit(e)} noValidate>
        <div
          className={`dropzone ${dragOver ? 'is-over' : ''}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            pickFile(e.dataTransfer.files[0]);
          }}
        >
          <span className="dropzone__icon">
            <Icon name={file ? 'file' : 'upload'} size={22} />
          </span>
          {file ? (
            <>
              <span className="strong">{file.name}</span>
              <span className="muted text-sm">{(file.size / 1024).toFixed(1)} Ko · cliquez pour changer</span>
            </>
          ) : (
            <>
              <span className="strong">Déposez le fichier ici ou cliquez pour choisir</span>
              <span className="muted text-sm">.txt, UTF-8, 1 Mo au maximum</span>
            </>
          )}
          <input
            type="file"
            accept=".txt,text/plain"
            aria-label="Fichier de transcription (.txt)"
            onChange={(e) => pickFile(e.target.files?.[0])}
            disabled={loading}
          />
        </div>

        <div className="form-grid">
          <div className="field">
            <label className="label" htmlFor="titre">
              Titre <span className="req">*</span>
            </label>
            <input
              id="titre"
              className="input"
              value={titre}
              maxLength={200}
              placeholder="ex. Point d'avancement du sprint"
              onChange={(e) => setTitre(e.target.value)}
              disabled={loading}
              required
            />
          </div>
          <div className="field">
            <label className="label" htmlFor="date_reunion">
              Date de la réunion <span className="req">*</span>
            </label>
            <input
              id="date_reunion"
              type="date"
              className="input"
              value={dateReunion}
              onChange={(e) => setDateReunion(e.target.value)}
              disabled={loading}
              required
            />
            <span className="hint">Sert de référence pour les échéances (« vendredi prochain »…).</span>
          </div>
        </div>

        {error && <Alert tone="danger">{error}</Alert>}

        {loading && (
          <Alert tone="info" title="Analyse en cours…">
            L'IA lit les échanges, puis le code vérifie chaque citation. Comptez 10 à 30 secondes.
          </Alert>
        )}

        <div className="form-actions">
          <button type="submit" className="btn btn--primary btn--lg" disabled={loading}>
            {loading ? <span className="spinner" aria-hidden="true" /> : <Icon name="sparkle" size={18} />}
            {loading ? 'Analyse…' : 'Analyser la transcription'}
          </button>
          <Link to="/" className="btn btn--ghost">
            Annuler
          </Link>
        </div>
      </form>
    </div>
  );
};
