/** Règles d'affichage des tâches partagées par plusieurs écrans. */
import { Task } from './api';
import { todayLocalISO } from './dates';

/** Une tâche non terminée dont l'échéance est passée. */
export function isOverdue(task: Task, today: string = todayLocalISO()): boolean {
  return task.statut !== 'terminee' && task.echeance_date !== null && task.echeance_date < today;
}

/** Une tâche non terminée à échéance dans les `days` prochains jours (aujourd'hui compris). */
export function isDueSoon(task: Task, days = 3, today: string = todayLocalISO()): boolean {
  if (task.statut === 'terminee' || task.echeance_date === null) return false;
  const limit = new Date(`${today}T00:00:00`);
  limit.setDate(limit.getDate() + days);
  const limitIso = `${limit.getFullYear()}-${String(limit.getMonth() + 1).padStart(2, '0')}-${String(limit.getDate()).padStart(2, '0')}`;
  return task.echeance_date >= today && task.echeance_date <= limitIso;
}

/** Nombre de jours entre aujourd'hui et l'échéance (négatif : retard). */
export function daysUntil(dateIso: string, today: string = todayLocalISO()): number {
  const a = new Date(`${today}T00:00:00`).getTime();
  const b = new Date(`${dateIso}T00:00:00`).getTime();
  return Math.round((b - a) / 86_400_000);
}

/** « Aujourd'hui », « Demain », « Dans 3 j », « Retard de 2 j ». */
export function relativeDeadline(dateIso: string, today: string = todayLocalISO()): string {
  const diff = daysUntil(dateIso, today);
  if (diff === 0) return "Aujourd'hui";
  if (diff === 1) return 'Demain';
  if (diff > 1) return `Dans ${diff} j`;
  return `Retard de ${-diff} j`;
}
