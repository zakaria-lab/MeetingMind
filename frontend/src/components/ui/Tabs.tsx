import React, { useRef } from 'react';

export interface TabDef<K extends string> {
  key: K;
  label: string;
  count?: number;
  /** Pastille : au moins un élément à vérifier dans l'onglet. */
  flagged?: boolean;
}

interface TabsProps<K extends string> {
  tabs: TabDef<K>[];
  active: K;
  onChange: (key: K) => void;
  label: string;
  idPrefix: string;
}

/** Onglets accessibles (rôle tablist, flèches gauche/droite, Début/Fin). */
export function Tabs<K extends string>({ tabs, active, onChange, label, idPrefix }: TabsProps<K>): React.ReactElement {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);

  const onKeyDown = (event: React.KeyboardEvent, index: number) => {
    const last = tabs.length - 1;
    const target =
      event.key === 'ArrowRight' ? (index === last ? 0 : index + 1)
      : event.key === 'ArrowLeft' ? (index === 0 ? last : index - 1)
      : event.key === 'Home' ? 0
      : event.key === 'End' ? last
      : null;
    if (target === null) return;
    event.preventDefault();
    onChange(tabs[target].key);
    refs.current[target]?.focus();
  };

  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((tab, index) => (
        <button
          key={tab.key}
          ref={(el) => (refs.current[index] = el)}
          type="button"
          role="tab"
          className="tab"
          id={`${idPrefix}-tab-${tab.key}`}
          aria-controls={`${idPrefix}-panel-${tab.key}`}
          aria-selected={active === tab.key}
          tabIndex={active === tab.key ? 0 : -1}
          onClick={() => onChange(tab.key)}
          onKeyDown={(e) => onKeyDown(e, index)}
        >
          {tab.label}
          {tab.count !== undefined && <span className="tab__count">{tab.count}</span>}
          {tab.flagged && <span className="tab__flag" aria-label="éléments à vérifier" />}
        </button>
      ))}
    </div>
  );
}

/** Panneau associé à un onglet. */
export const TabPanel: React.FC<{ idPrefix: string; tabKey: string; children: React.ReactNode }> = ({ idPrefix, tabKey, children }) => (
  <div role="tabpanel" id={`${idPrefix}-panel-${tabKey}`} aria-labelledby={`${idPrefix}-tab-${tabKey}`} tabIndex={0}>
    {children}
  </div>
);
