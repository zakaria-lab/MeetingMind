/**
 * Client API typé unique pour MeetingMind AI.
 * Aucun composant React n'effectue d'appel fetch directement.
 * Si l'authentification est active, chaque appel porte le jeton d'accès.
 */
import { auth } from './auth';

export type MeetingStatus = 'brouillon' | 'valide';
export type TaskStatus = 'a_faire' | 'en_cours' | 'terminee';
export type N8nSendStatus = 'envoye' | 'echec';
export type MeetingOrigin = 'import' | 'enregistrement';
export type RecordingStatus =
  | 'enregistrement'
  | 'en_attente'
  | 'transcription'
  | 'relecture'
  | 'analyse'
  | 'termine'
  | 'erreur';

export interface Decision {
  id: number;
  meeting_id: number;
  texte: string;
  source: string;
  a_verifier: boolean;
  raison_verification: string | null;
  /** Début du passage cité dans l'enregistrement (s), calculé par le serveur. */
  debut_secondes: number | null;
}

export interface Task {
  id: number;
  meeting_id: number;
  description: string;
  responsable: string | null;
  echeance_texte: string | null;
  echeance_date: string | null;
  statut: TaskStatus;
  source: string;
  a_verifier: boolean;
  raison_verification: string | null;
  calendar_event_id: string | null;
  debut_secondes: number | null;
}

export interface DiscussionPoint {
  id: number;
  meeting_id: number;
  ordre: number;
  titre: string;
  synthese: string;
  source: string;
  a_verifier: boolean;
  raison_verification: string | null;
  debut_secondes: number | null;
}

export interface OpenPoint {
  id: number;
  meeting_id: number;
  ordre: number;
  question: string;
  source: string;
  a_verifier: boolean;
  raison_verification: string | null;
  debut_secondes: number | null;
}

export interface DiscussionPointUpdate {
  titre?: string;
  synthese?: string;
  source?: string;
  a_verifier?: boolean;
}

export interface OpenPointUpdate {
  question?: string;
  source?: string;
  a_verifier?: boolean;
}

export interface Recording {
  id: number;
  titre: string;
  date_reunion: string;
  statut: RecordingStatus;
  mime_type: string;
  nb_morceaux: number;
  taille_octets: number;
  duree_secondes: number | null;
  message_erreur: string | null;
  audio_supprime: boolean;
  meeting_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface RecordingCreate {
  titre: string;
  date_reunion: string;
  consentement: boolean;
  mime_type: string;
}

export interface TranscriptSegment {
  id: number;
  ordre: number;
  debut: number;
  fin: number;
  locuteur: string;
  texte: string;
}

export interface MeetingSummary {
  id: number;
  titre: string;
  date_reunion: string;
  statut: MeetingStatus;
  created_at: string;
  envoi_n8n_statut: N8nSendStatus | null;
  envoi_n8n_date: string | null;
  origine: MeetingOrigin;
}

export interface MeetingDetail extends MeetingSummary {
  transcription: string;
  resume: string | null;
  envoi_n8n_erreur: string | null;
  decisions: Decision[];
  tasks: Task[];
  points_discutes: DiscussionPoint[];
  points_ouverts: OpenPoint[];
}

export interface Contact {
  id: number;
  nom: string;
  email: string;
}

export interface ContactInput {
  nom?: string;
  email?: string;
}

export interface N8nIntegrationStatus {
  actif: boolean;
}

export interface DecisionCreate {
  texte: string;
  source: string;
}

export interface DecisionUpdate {
  texte?: string;
  source?: string;
  a_verifier?: boolean;
  raison_verification?: string | null;
}

export interface TaskCreate {
  description: string;
  responsable?: string | null;
  echeance_texte?: string | null;
  echeance_date?: string | null;
  statut?: TaskStatus;
  source: string;
}

export interface TaskUpdate {
  description?: string;
  responsable?: string | null;
  echeance_texte?: string | null;
  echeance_date?: string | null;
  statut?: TaskStatus;
  source?: string;
  a_verifier?: boolean;
  raison_verification?: string | null;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

const API_BASE = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000';

/**
 * Appel HTTP vers l'API avec l'en-tête Authorization quand une session existe.
 * Une réponse 401 ferme la session locale : l'écran de connexion réapparaît.
 */
async function apiFetch(input: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = await auth.getAccessToken();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  // Seul appel à fetch de toute l'application (ne pas remplacer par apiFetch :
  // la fonction s'appellerait elle-même sans fin).
  const res = await fetch(input, { ...init, headers });
  if (res.status === 401 && token) {
    await auth.signOut();
  }
  return res;
}

/**
 * Traite une réponse HTTP et extrait le message d'erreur si la requête a échoué.
 */
async function handleResponse<T>(res: Response): Promise<T> {
  if (res.status === 204) {
    return {} as T;
  }

  if (!res.ok) {
    let errorMessage = `Erreur HTTP ${res.status}`;
    try {
      const errorData = await res.json();
      if (errorData && typeof errorData.detail === 'string') {
        errorMessage = errorData.detail;
      } else if (Array.isArray(errorData.detail)) {
        errorMessage = errorData.detail.map((e: { msg?: string }) => e.msg || '').join(', ');
      }
    } catch {
      // Échec du parsing JSON, on conserve le message par défaut
    }
    throw new ApiError(res.status, errorMessage);
  }

  return res.json() as Promise<T>;
}

export const api = {
  /**
   * Crée et analyse une nouvelle réunion via un fichier .txt, titre et date.
   */
  async createMeeting(titre: string, dateReunion: string, file: File): Promise<MeetingDetail> {
    const formData = new FormData();
    formData.append('titre', titre);
    formData.append('date_reunion', dateReunion);
    formData.append('file', file);

    const res = await apiFetch(`${API_BASE}/meetings`, {
      method: 'POST',
      body: formData,
    });
    return handleResponse<MeetingDetail>(res);
  },

  /**
   * Liste les réunions triées par date décroissante avec recherche textuelle optionnelle.
   */
  async getMeetings(q?: string): Promise<MeetingSummary[]> {
    const url = new URL(`${API_BASE}/meetings`);
    if (q && q.trim()) {
      url.searchParams.set('q', q.trim());
    }
    const res = await apiFetch(url.toString());
    return handleResponse<MeetingSummary[]>(res);
  },

  /**
   * Récupère le compte rendu complet d'une réunion avec ses décisions et tâches.
   */
  async getMeeting(id: number): Promise<MeetingDetail> {
    const res = await apiFetch(`${API_BASE}/meetings/${id}`);
    return handleResponse<MeetingDetail>(res);
  },

  /**
   * Modifie le titre ou le résumé d'une réunion.
   */
  async patchMeeting(id: number, data: { titre?: string; resume?: string }): Promise<MeetingDetail> {
    const res = await apiFetch(`${API_BASE}/meetings/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<MeetingDetail>(res);
  },
   
  /**
   * Valide formellement une réunion (statut 'valide'). Rejette en 409 s'il reste des éléments à vérifier.
   */
  async validateMeeting(id: number): Promise<MeetingDetail> {
    const res = await apiFetch(`${API_BASE}/meetings/${id}/validate`, {
      method: 'POST',
    });
    return handleResponse<MeetingDetail>(res);
  },

  /**
   * Ajoute une décision manuelle à une réunion.
   */
  async addDecision(meetingId: number, data: DecisionCreate): Promise<Decision> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/decisions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<Decision>(res);
  },

  /**
   * Modifie une décision d'une réunion.
   */
  async patchDecision(meetingId: number, decisionId: number, data: DecisionUpdate): Promise<Decision> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/decisions/${decisionId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<Decision>(res);
  },

  /**
   * Supprime une décision d'une réunion.
   */
  async deleteDecision(meetingId: number, decisionId: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/decisions/${decisionId}`, {
      method: 'DELETE',
    });
    return handleResponse<void>(res);
  },

  /**
   * Ajoute une tâche manuelle à une réunion.
   */
  async addTask(meetingId: number, data: TaskCreate): Promise<Task> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/tasks`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<Task>(res);
  },

  /**
   * Modifie une tâche depuis une réunion.
   */
  async patchTask(meetingId: number, taskId: number, data: TaskUpdate): Promise<Task> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/tasks/${taskId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<Task>(res);
  },

  /**
   * Supprime une tâche d'une réunion.
   */
  async deleteTask(meetingId: number, taskId: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/tasks/${taskId}`, {
      method: 'DELETE',
    });
    return handleResponse<void>(res);
  },

  /**
   * Récupère la liste transverse de toutes les tâches avec filtres.
   */
  async getTasks(params?: {
    statut?: TaskStatus;
    responsable?: string;
    en_retard?: boolean;
  }): Promise<Task[]> {
    const url = new URL(`${API_BASE}/tasks`);
    if (params?.statut) {
      url.searchParams.set('statut', params.statut);
    }
    if (params?.responsable && params.responsable.trim()) {
      url.searchParams.set('responsable', params.responsable.trim());
    }
    if (params?.en_retard !== undefined) {
      url.searchParams.set('en_retard', String(params.en_retard));
    }

    const res = await apiFetch(url.toString());
    return handleResponse<Task[]>(res);
  },

  /**
   * Met à jour le statut ou les champs d'une tâche de façon transverse.
   */
  async patchTaskDirect(taskId: number, data: TaskUpdate): Promise<Task> {
    const res = await apiFetch(`${API_BASE}/tasks/${taskId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<Task>(res);
  },

  /**
   * Renvoie immédiatement une réunion validée vers n8n (statut d'envoi en retour).
   */
  async resendMeeting(id: number): Promise<MeetingDetail> {
    const res = await apiFetch(`${API_BASE}/meetings/${id}/resend`, { method: 'POST' });
    return handleResponse<MeetingDetail>(res);
  },

  /**
   * Indique si l'intégration n8n est configurée côté backend.
   */
  async getN8nStatus(): Promise<N8nIntegrationStatus> {
    const res = await apiFetch(`${API_BASE}/integrations/n8n`);
    return handleResponse<N8nIntegrationStatus>(res);
  },

  /**
   * Annuaire des contacts (e-mail des responsables), trié par nom.
   */
  async getContacts(): Promise<Contact[]> {
    const res = await apiFetch(`${API_BASE}/contacts`);
    return handleResponse<Contact[]>(res);
  },

  async createContact(data: Required<ContactInput>): Promise<Contact> {
    const res = await apiFetch(`${API_BASE}/contacts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<Contact>(res);
  },

  async updateContact(id: number, data: ContactInput): Promise<Contact> {
    const res = await apiFetch(`${API_BASE}/contacts/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<Contact>(res);
  },

  async deleteContact(id: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/contacts/${id}`, { method: 'DELETE' });
    await handleResponse<void>(res);
  },

  // --- Points discutés et points ouverts (enregistrements) ---

  async patchDiscussionPoint(meetingId: number, pointId: number, data: DiscussionPointUpdate): Promise<DiscussionPoint> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/points-discutes/${pointId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<DiscussionPoint>(res);
  },

  async deleteDiscussionPoint(meetingId: number, pointId: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/points-discutes/${pointId}`, { method: 'DELETE' });
    await handleResponse<void>(res);
  },

  async patchOpenPoint(meetingId: number, pointId: number, data: OpenPointUpdate): Promise<OpenPoint> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/points-ouverts/${pointId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<OpenPoint>(res);
  },

  async deleteOpenPoint(meetingId: number, pointId: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/meetings/${meetingId}/points-ouverts/${pointId}`, { method: 'DELETE' });
    await handleResponse<void>(res);
  },

  // --- Enregistrements (phase 4) ---

  async createRecording(data: RecordingCreate): Promise<Recording> {
    const res = await apiFetch(`${API_BASE}/recordings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<Recording>(res);
  },

  async getRecordings(): Promise<Recording[]> {
    const res = await apiFetch(`${API_BASE}/recordings`);
    return handleResponse<Recording[]>(res);
  },

  async getRecording(id: number): Promise<Recording> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}`);
    return handleResponse<Recording>(res);
  },

  /** Envoie un morceau audio brut (renvoyer le même index le remplace). */
  async uploadChunk(id: number, index: number, chunk: Blob, mimeType: string): Promise<Recording> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}/chunks/${index}`, {
      method: 'PUT',
      headers: { 'Content-Type': mimeType },
      body: chunk,
    });
    return handleResponse<Recording>(res);
  },

  async getReceivedChunks(id: number): Promise<number[]> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}/chunks`);
    return (await handleResponse<{ indices: number[] }>(res)).indices;
  },

  async finishRecording(id: number, dureeSecondes: number | null): Promise<Recording> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}/finish`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ duree_secondes: dureeSecondes }),
    });
    return handleResponse<Recording>(res);
  },

  async retryRecording(id: number): Promise<Recording> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}/retry`, { method: 'POST' });
    return handleResponse<Recording>(res);
  },

  async getSegments(id: number): Promise<TranscriptSegment[]> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}/segments`);
    return handleResponse<TranscriptSegment[]>(res);
  },

  async patchSegment(id: number, segmentId: number, data: { texte?: string; locuteur?: string }): Promise<TranscriptSegment> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}/segments/${segmentId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    });
    return handleResponse<TranscriptSegment>(res);
  },

  async renameSpeaker(id: number, ancien: string, nouveau: string): Promise<number> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}/speakers/rename`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ancien, nouveau }),
    });
    return (await handleResponse<{ segments_modifies: number }>(res)).segments_modifies;
  },

  async analyzeRecording(id: number): Promise<Recording> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirmer_relecture: true }),
    });
    return handleResponse<Recording>(res);
  },

  async deleteRecording(id: number): Promise<void> {
    const res = await apiFetch(`${API_BASE}/recordings/${id}`, { method: 'DELETE' });
    await handleResponse<void>(res);
  },
};
