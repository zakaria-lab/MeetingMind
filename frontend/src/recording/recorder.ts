/**
 * Enregistrement audio par morceaux et envoi fiable vers l'API (phase 4).
 *
 * - MediaRecorder produit un morceau toutes les `timesliceMs` (10 s par défaut) ;
 *   le premier contient l'en-tête du fichier, les suivants le prolongent.
 * - Chaque morceau est envoyé dans l'ordre et conservé en mémoire tant que le
 *   serveur ne l'a pas accepté : après une coupure réseau, l'envoi reprend
 *   (attente progressive, relance immédiate au retour du réseau).
 * - À l'arrêt, la liste des morceaux reçus par le serveur est comparée à
 *   l'envoi : les manquants sont renvoyés avant de terminer.
 *
 * Limites des navigateurs : la capture de l'audio d'un onglet ou de l'écran
 * (`getDisplayMedia`) n'existe que sur ordinateur, et ne fournit de l'audio
 * qu'avec Chrome et Edge (case « Partager l'audio » à cocher) ; Firefox et
 * Safari ne transmettent pas l'audio. Sur téléphone, seul le micro est
 * disponible. Recharger la page pendant l'enregistrement perd les morceaux
 * non encore envoyés.
 */
import { api, ApiError } from '../api';

export type AudioSource = 'micro' | 'onglet';

export interface UploadState {
  /** Morceaux acceptés par le serveur. */
  sent: number;
  /** Morceaux en attente d'envoi. */
  pending: number;
  /** Dernière erreur d'envoi (null si tout va bien). */
  lastError: string | null;
}

export interface RecorderCallbacks {
  onLevel?: (level: number) => void;
  onUpload?: (state: UploadState) => void;
  /** La source s'est arrêtée d'elle-même (partage d'onglet interrompu, micro débranché). */
  onSourceEnded?: () => void;
}

const MIME_CANDIDATES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'];
const MAX_RETRY_DELAY_MS = 30_000;
const FINAL_ATTEMPTS = 6;

/** Premier format audio pris en charge par ce navigateur (null si aucun). */
export function pickMimeType(): string | null {
  if (typeof MediaRecorder === 'undefined') return null;
  return MIME_CANDIDATES.find((type) => MediaRecorder.isTypeSupported(type)) ?? null;
}

/** La capture d'un onglet ou de l'écran est-elle proposée par ce navigateur ? */
export function canCaptureTab(): boolean {
  return typeof navigator !== 'undefined' && !!navigator.mediaDevices && 'getDisplayMedia' in navigator.mediaDevices;
}

/** Ouvre la source audio choisie ; message d'erreur en français si impossible. */
export async function openAudioSource(source: AudioSource): Promise<MediaStream> {
  if (!navigator.mediaDevices) {
    throw new Error('Ce navigateur ne donne pas accès au micro (page non sécurisée ou navigateur trop ancien).');
  }
  try {
    if (source === 'micro') {
      return await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
    }
    const stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true });
    if (stream.getAudioTracks().length === 0) {
      stream.getTracks().forEach((track) => track.stop());
      throw new Error(
        "Aucun son partagé. Choisissez un onglet et cochez « Partager l'audio de l'onglet » (Chrome ou Edge uniquement)."
      );
    }
    return stream;
  } catch (err) {
    if (err instanceof DOMException && err.name === 'NotAllowedError') {
      throw new Error(source === 'micro' ? "Accès au micro refusé par le navigateur." : 'Partage annulé.');
    }
    if (err instanceof DOMException && err.name === 'NotFoundError') {
      throw new Error('Aucun micro détecté.');
    }
    throw err instanceof Error ? err : new Error(String(err));
  }
}

interface PendingChunk {
  index: number;
  blob: Blob;
}

const sleep = (ms: number) => new Promise<void>((resolve) => window.setTimeout(resolve, ms));

/** Enregistreur d'une session : capture, découpage, envoi, niveau sonore. */
export class ChunkedRecorder {
  private readonly recorder: MediaRecorder;
  private readonly queue: PendingChunk[] = [];
  private nextIndex = 0;
  private sent = 0;
  private lastError: string | null = null;
  private uploading = false;
  private wakeUp: (() => void) | null = null;
  private stopped = false;
  private audioContext: AudioContext | null = null;
  private levelFrame = 0;
  private startedAt = 0;
  private pausedTotal = 0;
  private pausedAt: number | null = null;

  constructor(
    private readonly recordingId: number,
    private readonly mimeType: string,
    private readonly stream: MediaStream,
    private readonly callbacks: RecorderCallbacks = {},
    private readonly timesliceMs = 10_000
  ) {
    // Seules les pistes audio sont enregistrées (la vidéo d'un partage d'onglet est ignorée).
    const audioOnly = new MediaStream(stream.getAudioTracks());
    this.recorder = new MediaRecorder(audioOnly, { mimeType, audioBitsPerSecond: 32_000 });
    this.recorder.ondataavailable = (event: BlobEvent) => {
      if (event.data && event.data.size > 0) {
        this.queue.push({ index: this.nextIndex++, blob: event.data });
        this.notify();
        void this.pump();
      }
    };
    stream.getAudioTracks().forEach((track) => {
      track.onended = () => this.callbacks.onSourceEnded?.();
    });
    window.addEventListener('online', this.handleOnline);
  }

  /** Démarre la capture et la mesure du niveau sonore. */
  start(): void {
    this.startedAt = performance.now();
    this.recorder.start(this.timesliceMs);
    this.startLevelMeter();
  }

  pause(): void {
    if (this.recorder.state === 'recording') {
      this.recorder.pause();
      this.pausedAt = performance.now();
    }
  }

  resume(): void {
    if (this.recorder.state === 'paused') {
      this.recorder.resume();
      if (this.pausedAt !== null) this.pausedTotal += performance.now() - this.pausedAt;
      this.pausedAt = null;
    }
  }

  get isPaused(): boolean {
    return this.recorder.state === 'paused';
  }

  /** Durée enregistrée, pauses exclues (secondes). */
  elapsedSeconds(): number {
    if (!this.startedAt) return 0;
    const now = this.pausedAt ?? performance.now();
    return Math.max(0, (now - this.startedAt - this.pausedTotal) / 1000);
  }

  /**
   * Arrête la capture, envoie tout ce qui reste (renvoi des morceaux absents
   * côté serveur), puis termine l'enregistrement : la transcription démarre.
   */
  async stopAndFinish(): Promise<void> {
    const duration = this.elapsedSeconds();
    if (this.recorder.state !== 'inactive') {
      const lastChunk = new Promise<void>((resolve) => {
        this.recorder.addEventListener('stop', () => resolve(), { once: true });
      });
      this.recorder.stop();
      await lastChunk;
    }
    this.releaseSource();
    this.stopped = true;
    await this.flush();
    await api.finishRecording(this.recordingId, Math.round(duration * 10) / 10);
    window.removeEventListener('online', this.handleOnline);
  }

  /** Abandon sans envoi final (la session reste au statut « enregistrement »). */
  cancel(): void {
    if (this.recorder.state !== 'inactive') this.recorder.stop();
    this.releaseSource();
    this.stopped = true;
    this.queue.length = 0;
    window.removeEventListener('online', this.handleOnline);
  }

  private readonly handleOnline = () => {
    this.wakeUp?.();
  };

  private notify(): void {
    this.callbacks.onUpload?.({ sent: this.sent, pending: this.queue.length, lastError: this.lastError });
  }

  /** Envoie la file dans l'ordre ; en cas d'échec, attente progressive puis nouvel essai. */
  private async pump(): Promise<void> {
    if (this.uploading) return;
    this.uploading = true;
    let delay = 1000;
    try {
      while (this.queue.length > 0) {
        const chunk = this.queue[0];
        try {
          await api.uploadChunk(this.recordingId, chunk.index, chunk.blob, this.mimeType);
          this.queue.shift();
          this.sent += 1;
          this.lastError = null;
          delay = 1000;
          this.notify();
        } catch (err) {
          // 400 / 409 : le serveur refuse ce morceau, inutile d'insister.
          if (err instanceof ApiError && (err.status === 400 || err.status === 409 || err.status === 404)) {
            this.lastError = err.message;
            this.notify();
            throw err;
          }
          this.lastError = 'Connexion perdue : nouvel essai automatique…';
          this.notify();
          if (this.stopped) return; // flush() gère les derniers essais
          await Promise.race([sleep(delay), new Promise<void>((resolve) => (this.wakeUp = resolve))]);
          this.wakeUp = null;
          delay = Math.min(delay * 2, MAX_RETRY_DELAY_MS);
        }
      }
    } finally {
      this.uploading = false;
    }
  }

  /** Derniers envois avant de terminer, puis vérification auprès du serveur. */
  private async flush(): Promise<void> {
    for (let attempt = 0; attempt < FINAL_ATTEMPTS && this.queue.length > 0; attempt += 1) {
      await this.pump();
      if (this.queue.length > 0) await sleep(Math.min(1000 * 2 ** attempt, MAX_RETRY_DELAY_MS));
    }
    if (this.queue.length > 0) {
      throw new Error(
        `${this.queue.length} morceau(x) n'ont pas pu être envoyés. Vérifiez la connexion puis réessayez « Terminer ».`
      );
    }
    const received = new Set(await api.getReceivedChunks(this.recordingId));
    const missing = Array.from({ length: this.nextIndex }, (_, i) => i).filter((i) => !received.has(i));
    if (missing.length > 0) {
      throw new Error(`Le serveur n'a pas reçu les morceaux ${missing.join(', ')}.`);
    }
  }

  /** Niveau sonore (0 à 1) calculé sur le signal, pour le vu-mètre. */
  private startLevelMeter(): void {
    if (!this.callbacks.onLevel || typeof AudioContext === 'undefined') return;
    this.audioContext = new AudioContext();
    const analyser = this.audioContext.createAnalyser();
    analyser.fftSize = 1024;
    this.audioContext.createMediaStreamSource(new MediaStream(this.stream.getAudioTracks())).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    const tick = () => {
      analyser.getFloatTimeDomainData(samples);
      let sum = 0;
      for (const value of samples) sum += value * value;
      const rms = Math.sqrt(sum / samples.length);
      this.callbacks.onLevel?.(this.isPaused ? 0 : Math.min(1, rms * 4));
      this.levelFrame = requestAnimationFrame(tick);
    };
    tick();
  }

  private releaseSource(): void {
    cancelAnimationFrame(this.levelFrame);
    void this.audioContext?.close();
    this.audioContext = null;
    this.stream.getTracks().forEach((track) => track.stop());
    this.callbacks.onLevel?.(0);
  }
}

/** Taille lisible (octets -> « 1,2 Mo »). */
export function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} Ko`;
  return `${(bytes / (1024 * 1024)).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Mo`;
}
