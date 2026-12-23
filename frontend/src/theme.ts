/**
 * Thème de l'interface : « système » (prefers-color-scheme), « clair » ou « sombre ».
 * Le choix manuel est mémorisé dans le navigateur (localStorage) et appliqué
 * par l'attribut data-theme de <html> (voir styles/tokens.css).
 */
import { useCallback, useEffect, useState } from 'react';

export type ThemeChoice = 'system' | 'light' | 'dark';

const STORAGE_KEY = 'meetingmind-theme';

function readChoice(): ThemeChoice {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return value === 'light' || value === 'dark' ? value : 'system';
  } catch {
    return 'system';
  }
}

/** Applique le thème au document (appelé aussi avant le premier rendu). */
export function applyTheme(choice: ThemeChoice = readChoice()): void {
  const root = document.documentElement;
  if (choice === 'system') root.removeAttribute('data-theme');
  else root.setAttribute('data-theme', choice);
}

/** Choix courant et fonction de changement (mémorisée). */
export function useTheme(): [ThemeChoice, (choice: ThemeChoice) => void] {
  const [choice, setChoice] = useState<ThemeChoice>(readChoice);

  useEffect(() => applyTheme(choice), [choice]);

  const update = useCallback((next: ThemeChoice) => {
    try {
      if (next === 'system') window.localStorage.removeItem(STORAGE_KEY);
      else window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // Stockage indisponible (navigation privée) : le choix vaut pour la session.
    }
    setChoice(next);
  }, []);

  return [choice, update];
}
