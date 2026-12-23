import { RecordingStatus } from '../api';

/** Libellés français des statuts d'un enregistrement. */
export const STATUS_LABELS: Record<RecordingStatus, string> = {
  enregistrement: 'Enregistrement interrompu',
  en_attente: 'En attente de transcription',
  transcription: 'Transcription en cours',
  relecture: 'À relire',
  analyse: 'Analyse en cours',
  termine: 'Terminé',
  erreur: 'Erreur',
};

/** Statuts pendant lesquels le serveur travaille : l'écran de suivi relit l'état. */
export const BUSY_STATUSES: RecordingStatus[] = ['en_attente', 'transcription', 'analyse'];
