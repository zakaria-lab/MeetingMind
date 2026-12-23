import React, { useCallback, useEffect, useState } from 'react';
import { api, Contact } from '../api';
import { ThemeChoice, useTheme } from '../theme';
import { useConfirm, useToast } from '../components/ui/feedback';
import { Icon, IconName } from '../components/ui/Icon';
import { Badge, Card, EmptyState, ErrorState, errorMessage, PageHeader, SkeletonList } from '../components/ui/primitives';

const THEMES: { value: ThemeChoice; label: string; icon: IconName }[] = [
  { value: 'light', label: 'Clair', icon: 'sun' },
  { value: 'system', label: 'Système', icon: 'monitor' },
  { value: 'dark', label: 'Sombre', icon: 'moon' },
];

/**
 * Paramètres : apparence, état de l'intégration n8n et annuaire des contacts.
 * L'e-mail d'un contact est utilisé par n8n pour prévenir le responsable
 * d'une tâche (correspondance sur le nom, sans tenir compte de la casse).
 */
export const SettingsPage: React.FC = () => {
  const toast = useToast();
  const confirm = useConfirm();
  const [theme, setTheme] = useTheme();
  const [contacts, setContacts] = useState<Contact[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [n8nActive, setN8nActive] = useState<boolean | null | undefined>(undefined);
  const [nom, setNom] = useState<string>('');
  const [email, setEmail] = useState<string>('');
  const [saving, setSaving] = useState<boolean>(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editNom, setEditNom] = useState<string>('');
  const [editEmail, setEditEmail] = useState<string>('');

  const load = useCallback(async () => {
    setError(null);
    try {
      setContacts(await api.getContacts());
    } catch (err) {
      setError(errorMessage(err, 'Impossible de charger les contacts.'));
    }
  }, []);

  useEffect(() => {
    void load();
    api
      .getN8nStatus()
      .then((status) => setN8nActive(status.actif))
      .catch(() => setN8nActive(null));
  }, [load]);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!nom.trim() || !email.trim()) {
      toast.error('Le nom et l’e-mail sont obligatoires.');
      return;
    }
    setSaving(true);
    try {
      await api.createContact({ nom: nom.trim(), email: email.trim() });
      toast.success(`Contact « ${nom.trim()} » ajouté.`);
      setNom('');
      setEmail('');
      await load();
    } catch (err) {
      toast.error(errorMessage(err, 'Échec de l’ajout du contact.'));
    } finally {
      setSaving(false);
    }
  };

  const saveEdit = async (contactId: number) => {
    try {
      await api.updateContact(contactId, { nom: editNom.trim(), email: editEmail.trim() });
      setEditingId(null);
      toast.success('Contact mis à jour.');
      await load();
    } catch (err) {
      toast.error(errorMessage(err, 'Échec de la modification.'));
    }
  };

  const remove = async (contact: Contact) => {
    const ok = await confirm({
      title: 'Supprimer ce contact ?',
      message: `${contact.nom} ne recevra plus d'e-mail pour ses tâches. Cette action est définitive.`,
      confirmLabel: 'Supprimer',
      danger: true,
    });
    if (!ok) return;
    try {
      await api.deleteContact(contact.id);
      toast.success('Contact supprimé.');
      await load();
    } catch (err) {
      toast.error(errorMessage(err, 'Échec de la suppression.'));
    }
  };

  return (
    <div className="page page--narrow">
      <PageHeader title="Paramètres" lead="Apparence, intégration avec l’agenda et les e-mails, annuaire des responsables." />

      <Card title="Apparence" icon="sun">
        <div className="row row--between">
          <p className="text-sm muted">« Système » suit le réglage clair ou sombre de votre appareil.</p>
          <div className="segmented" role="radiogroup" aria-label="Thème">
            {THEMES.map((option) => (
              <button key={option.value} type="button" role="radio" aria-checked={theme === option.value} onClick={() => setTheme(option.value)}>
                <Icon name={option.icon} size={16} /> {option.label}
              </button>
            ))}
          </div>
        </div>
      </Card>

      <Card
        title="Agenda et e-mails (n8n)"
        icon="send"
        actions={
          n8nActive === undefined ? null : n8nActive === true ? (
            <Badge tone="success" dot>
              Active
            </Badge>
          ) : n8nActive === false ? (
            <Badge dot>Désactivée</Badge>
          ) : (
            <Badge tone="danger" dot>
              État inconnu
            </Badge>
          )
        }
      >
        {n8nActive === true && (
          <p className="text-sm">
            À chaque validation, les tâches sont envoyées à n8n : un événement « toute la journée » est créé ou mis à jour dans Google Agenda pour
            chaque tâche datée, et le responsable est prévenu par e-mail si son adresse figure ci-dessous. En cas d’échec, un bouton « Renvoyer »
            apparaît sur la réunion.
          </p>
        )}
        {n8nActive === false && (
          <p className="text-sm">
            Renseignez <code>N8N_WEBHOOK_URL</code> et <code>N8N_SHARED_SECRET</code> dans le fichier <code>.env</code> du backend (voir{' '}
            <code>n8n/README.md</code>). La validation des réunions fonctionne sans n8n.
          </p>
        )}
        {n8nActive === null && <p className="text-sm muted">Le serveur est injoignable.</p>}
        {n8nActive === undefined && <p className="text-sm muted">Vérification…</p>}
      </Card>

      <Card title="Contacts" icon="users" subtitle="Le nom doit correspondre à celui du responsable dans les comptes rendus." bodyless>
        <form onSubmit={(e) => void create(e)} className="card__body" noValidate>
          <div className="row" style={{ alignItems: 'flex-end' }}>
            <div className="field field--grow">
              <label htmlFor="contact-nom" className="label">
                Nom
              </label>
              <input id="contact-nom" className="input" value={nom} onChange={(e) => setNom(e.target.value)} placeholder="ex. Valérie" disabled={saving} />
            </div>
            <div className="field field--grow">
              <label htmlFor="contact-email" className="label">
                E-mail
              </label>
              <input
                id="contact-email"
                type="email"
                className="input"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="ex. vous+valerie@gmail.com"
                disabled={saving}
              />
            </div>
            <button type="submit" className="btn btn--primary" disabled={saving}>
              <Icon name="plus" size={16} strokeWidth={2} /> Ajouter
            </button>
          </div>
        </form>

        {error ? (
          <ErrorState message={error} onRetry={() => void load()} />
        ) : contacts === null ? (
          <SkeletonList rows={2} label="Chargement des contacts" />
        ) : contacts.length === 0 ? (
          <EmptyState
            compact
            art="contacts"
            title="Aucun contact"
            text="Les tâches seront ajoutées à l’agenda, mais aucun e-mail ne sera envoyé aux responsables."
          />
        ) : (
          <div className="table-wrap" style={{ borderTop: '1px solid var(--border)' }}>
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Nom</th>
                  <th scope="col">E-mail</th>
                  <th scope="col">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {contacts.map((contact) =>
                  editingId === contact.id ? (
                    <tr key={contact.id}>
                      <td>
                        <input className="input" aria-label="Nom" value={editNom} onChange={(e) => setEditNom(e.target.value)} />
                      </td>
                      <td>
                        <input className="input" type="email" aria-label="E-mail" value={editEmail} onChange={(e) => setEditEmail(e.target.value)} />
                      </td>
                      <td style={{ whiteSpace: 'nowrap' }}>
                        <button className="btn btn--primary btn--sm" onClick={() => void saveEdit(contact.id)}>
                          Enregistrer
                        </button>{' '}
                        <button className="btn btn--ghost btn--sm" onClick={() => setEditingId(null)}>
                          Annuler
                        </button>
                      </td>
                    </tr>
                  ) : (
                    <tr key={contact.id}>
                      <td className="cell-main">{contact.nom}</td>
                      <td>{contact.email}</td>
                      <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                        <button
                          className="icon-btn"
                          aria-label={`Modifier ${contact.nom}`}
                          onClick={() => {
                            setEditingId(contact.id);
                            setEditNom(contact.nom);
                            setEditEmail(contact.email);
                          }}
                        >
                          <Icon name="edit" size={16} />
                        </button>
                        <button className="icon-btn icon-btn--danger" aria-label={`Supprimer ${contact.nom}`} onClick={() => void remove(contact)}>
                          <Icon name="trash" size={16} />
                        </button>
                      </td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
};
