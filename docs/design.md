# Système de design de MeetingMind AI (phase 5)

## Principes

- **Sobriété** : fonds blancs et gris très clairs, une seule couleur d'accent, bordures fines, ombres douces. Direction inspirée des outils de notes de réunion (référence de style demandée : hinoter.com), sans reprise de leur marque, logo ni contenu.
- **La preuve avant tout** : chaque élément extrait (point discuté, décision, tâche, point ouvert) montre sa citation littérale et, pour un enregistrement, l'instant où elle commence. Un élément douteux est surligné en orange avec son motif et un bouton « Confirmer » ; il n'est jamais masqué.
- **Une action principale par écran** (bouton bleu) : Enregistrer, Analyser, Valider, Créer le compte rendu.
- **États explicites partout** : squelettes pendant le chargement, état vide illustré (SVG), erreur avec « Réessayer », notification après chaque action, dialogue de confirmation avant toute suppression.

## Couleurs (`src/styles/tokens.css`)

| Rôle | Clair | Sombre |
|---|---|---|
| Fond de page `--bg` | `#f9fafb` | `#0d0f13` |
| Surface (cartes) `--surface` | `#ffffff` | `#15181e` |
| Bordure `--border` | `#e5e7eb` | `#2a2f38` |
| Texte `--text` / secondaire `--text-2` / discret `--text-3` | `#0d0f13` / `#4b5563` / `#6b7280` | `#f3f4f6` / `#b9bfca` / `#949cab` |
| Accent (boutons) `--accent` | `#4255ff` | `#4255ff` |
| Accent (liens, texte) `--accent-text` | `#3442d9` | `#9aa5ff` |
| Fond d'accent `--accent-soft` | `#ebedff` | bleu à 16 % |
| Succès / alerte / danger | `#0b694d` / `#92400e` / `#b42318` | `#5cd3a5` / `#f8c76b` / `#ff8a80` |

Contrastes (WCAG AA, texte courant ≥ 4,5:1) : blanc sur `#4255ff` ≈ 5,3:1 ; `--text-3` sur blanc ≈ 4,8:1 ; `--text-3` sombre sur `--surface` sombre ≈ 6:1. Les couleurs d'état sont toujours accompagnées d'un texte ou d'une icône (jamais la couleur seule).

**Thèmes** : par défaut, le thème suit `prefers-color-scheme`. Le choix manuel (Clair / Système / Sombre, dans la barre latérale et dans Paramètres) est mémorisé dans `localStorage` et appliqué par `data-theme` sur `<html>` avant le premier rendu.

## Typographie et espacements

- Pile système (`SF Pro Display`, `-apple-system`, `Segoe UI`…) : aucune police à télécharger, rendu natif sur chaque système.
- Titres en graisse 600, approche resserrée (`-0.02em`) ; titre de page de 30 px ; corps de 16 px, texte secondaire de 14 px.
- Espacements sur une base de 4 px (`--sp-1` à `--sp-12`) ; rayons de 6, 10, 16 px et pilules (`--r-pill`).

## Mise en page

- Barre latérale fixe (248 px) : bouton « Nouvel enregistrement », Tableau de bord, Enregistrer, Importer, puis Réunions, Tâches, Paramètres ; bascule de thème en bas.
- Sous 860 px : barre supérieure et menu en tiroir (fermeture par Échap, par le voile ou à la navigation). Tout l'enregistrement est utilisable sur téléphone.
- Contenu centré, largeur maximale de 1120 px (760 px pour les formulaires).

## Composants (`src/components/ui/`)

| Composant | Rôle |
|---|---|
| `Icon` | Icônes au trait dessinées pour le projet (SVG en ligne, aucune dépendance) |
| `PageHeader`, `Card` | En-tête de page (fil, titre, texte, actions) ; carte avec en-tête |
| `Badge`, `MeetingStatusBadge`, `VerifyBadge`, `OverdueBadge` | Brouillon, Validé, À vérifier, En retard… |
| `SourceQuote`, `Timestamp`, `VerifyNotice`, `Person` | Citation source, horodatage, encadré « à vérifier », responsable avec initiales |
| `Tabs`, `TabPanel` | Onglets accessibles (rôle `tablist`, flèches, Début/Fin) |
| `FeedbackProvider` (`useToast`, `useConfirm`) | Notifications et dialogue de confirmation (`<dialog>` natif) |
| `Skeleton`, `SkeletonList`, `PageSkeleton` | Squelettes de chargement |
| `EmptyState`, `ErrorState`, `Alert` | États vides illustrés, erreurs avec nouvel essai, alertes en ligne |

Classes utilitaires principales : `.btn` (`--primary`, `--secondary`, `--ghost`, `--danger`, `--sm`, `--lg`), `.input`, `.select`, `.textarea`, `.segmented`, `.choice-card`, `.dropzone`, `.table`, `.board`, `.list-item`, `.item` (`--flagged`), `.stepper`, `.recorder`, `.segment`.

## Écrans

- **Tableau de bord** : réunions, tâches ouvertes, en retard, à vérifier ; enregistrements en cours ; échéances proches (retards et 7 jours) ; réunions récentes ; éléments à vérifier.
- **Enregistrer** : titre, date, source du son en cartes, consentement obligatoire ; pendant l'enregistrement : chronomètre, barres de niveau, pause, état d'envoi des morceaux.
- **Suivi d'un enregistrement** : étapes animées, intervenants (renommage en place, ajout), segments éditables, confirmation de relecture, création du compte rendu.
- **Importer** : zone de dépôt du fichier `.txt`, titre prérempli à partir du nom du fichier.
- **Réunion** : onglets Résumé, Points discutés, Décisions, Tâches, Transcription ; pastille orange sur un onglet qui contient un élément à vérifier ; onglet dans l'URL (`?onglet=taches`) ; panneau agenda et e-mails après validation.
- **Tâches** : vue tableau ou colonnes (mémorisée), filtres responsable (au fil de la saisie), statut, retard ; retards marqués d'un filet rouge.
- **Réunions** : recherche au fil de la saisie, filtre Brouillons / Validées, origine et état d'envoi.
- **Paramètres** : apparence, état de n8n, contacts.

## Accessibilité

Lien « Aller au contenu », focus visible (anneau bleu), `aria-current` dans la navigation et les étapes, libellés sur tous les boutons d'icône, `role="alert"` pour les erreurs, `aria-live` pour les états qui changent, tableaux avec `caption` et `scope`, mouvements réduits si `prefers-reduced-motion`.
