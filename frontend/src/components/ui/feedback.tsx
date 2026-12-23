import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Icon } from './Icon';

/* ------------------------------------------------------------------ */
/* Notifications (toasts)                                              */
/* ------------------------------------------------------------------ */

type ToastKind = 'success' | 'error' | 'info';

interface ToastItem {
  id: number;
  kind: ToastKind;
  text: string;
}

interface ToastApi {
  success: (text: string) => void;
  error: (text: string) => void;
  info: (text: string) => void;
}

interface ConfirmOptions {
  title: string;
  message: string;
  confirmLabel?: string;
  /** Action destructive : bouton rouge. */
  danger?: boolean;
}

type ConfirmFn = (options: ConfirmOptions) => Promise<boolean>;

const ToastContext = createContext<ToastApi | null>(null);
const ConfirmContext = createContext<ConfirmFn | null>(null);

const TOAST_DURATION_MS = 4500;
const TOAST_ICONS: Record<ToastKind, 'check' | 'alert' | 'info'> = { success: 'check', error: 'alert', info: 'info' };

/**
 * Fournit les notifications et le dialogue de confirmation à toute l'application.
 * Les erreurs restent affichées plus longtemps et sont annoncées immédiatement
 * aux lecteurs d'écran (role="alert").
 */
export const FeedbackProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => setToasts((list) => list.filter((t) => t.id !== id)), []);

  const push = useCallback(
    (kind: ToastKind, text: string) => {
      const id = nextId.current++;
      setToasts((list) => [...list.slice(-3), { id, kind, text }]);
      window.setTimeout(() => dismiss(id), kind === 'error' ? TOAST_DURATION_MS * 2 : TOAST_DURATION_MS);
    },
    [dismiss]
  );

  const toastApi = useMemo<ToastApi>(
    () => ({
      success: (text) => push('success', text),
      error: (text) => push('error', text),
      info: (text) => push('info', text),
    }),
    [push]
  );

  // Dialogue de confirmation (élément <dialog> natif : focus et Échap gérés par le navigateur)
  const dialogRef = useRef<HTMLDialogElement>(null);
  const resolver = useRef<((value: boolean) => void) | null>(null);
  const [options, setOptions] = useState<ConfirmOptions | null>(null);

  const confirm = useCallback<ConfirmFn>((opts) => {
    setOptions(opts);
    return new Promise<boolean>((resolve) => {
      resolver.current = resolve;
    });
  }, []);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (options && dialog && !dialog.open) dialog.showModal();
  }, [options]);

  const close = (value: boolean) => {
    dialogRef.current?.close();
    resolver.current?.(value);
    resolver.current = null;
    setOptions(null);
  };

  return (
    <ToastContext.Provider value={toastApi}>
      <ConfirmContext.Provider value={confirm}>
        {children}
        <div className="toast-region" aria-live="polite">
          {toasts.map((toast) => (
            <div key={toast.id} className={`toast toast--${toast.kind}`} role={toast.kind === 'error' ? 'alert' : 'status'}>
              <span className="toast__icon">
                <Icon name={TOAST_ICONS[toast.kind]} size={18} />
              </span>
              <span className="toast__text">{toast.text}</span>
              <button className="toast__close" onClick={() => dismiss(toast.id)} aria-label="Fermer la notification">
                <Icon name="x" size={16} />
              </button>
            </div>
          ))}
        </div>
        <dialog
          ref={dialogRef}
          className="dialog"
          aria-labelledby="confirm-title"
          aria-describedby="confirm-text"
          onCancel={(event) => {
            event.preventDefault();
            close(false);
          }}
        >
          {options && (
            <>
              <div className="dialog__body">
                <span className="dialog__icon">
                  <Icon name={options.danger ? 'trash' : 'help'} size={20} />
                </span>
                <div>
                  <h2 id="confirm-title" className="dialog__title">
                    {options.title}
                  </h2>
                  <p id="confirm-text" className="dialog__text">
                    {options.message}
                  </p>
                </div>
              </div>
              <div className="dialog__actions">
                <button className="btn btn--secondary" onClick={() => close(false)} autoFocus>
                  Annuler
                </button>
                <button className={`btn ${options.danger ? 'btn--danger' : 'btn--primary'}`} onClick={() => close(true)}>
                  {options.confirmLabel ?? 'Confirmer'}
                </button>
              </div>
            </>
          )}
        </dialog>
      </ConfirmContext.Provider>
    </ToastContext.Provider>
  );
};

export function useToast(): ToastApi {
  const context = useContext(ToastContext);
  if (!context) throw new Error('useToast doit être utilisé sous FeedbackProvider.');
  return context;
}

export function useConfirm(): ConfirmFn {
  const context = useContext(ConfirmContext);
  if (!context) throw new Error('useConfirm doit être utilisé sous FeedbackProvider.');
  return context;
}
