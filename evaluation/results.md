# Résultats des évaluations reproductibles MeetingMind AI

Ce document consigne l'historique de toutes les campagnes d'évaluation reproductibles menées sur le jeu de données de référence (`data/transcripts/` et `data/annotations/`).

Chaque configuration testée (modèle, version du prompt) dispose de son propre compte rendu synthétique et détaillé sans écraser les campagnes antérieures.

---
## Évaluation — Modèle : `gemini-2.5-flash` | Prompt : `v3` | Date : `2026-12-27 17:53:08`

| Réunion | Décisions (P / R / F1) | Tâches (P / R / F1) | Exact. Resp. | Exact. Échéance | Hallucinations |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `reunion_01` | 100.0% / 100.0% / **1.00** | 100.0% / 50.0% / **0.67** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_02` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_03` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_04` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_05` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 0.0% | 0.0% (0) |
| `reunion_06` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_07` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_08` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| **GLOBAL (8 réunions)** | **100.0% / 100.0% / 1.00** | **100.0% / 89.5% / 0.94** | **100.0%** | **82.4%** | **0.0% (0)** |

### Analyse détaillée des écarts constatés

#### `reunion_01`
- [Faux Négatif - Tâche] Manquée : « Vérifier les coûts d'infrastructure associés. »
- [Faux Négatif - Tâche] Manquée : « Partager les accès au cluster dès qu'il sera opérationnel. »

#### `reunion_05`
- [Écart Échéance] Tâche « Finaliser les visuels publicitaires. » : calculé='2026-11-20' vs annoté='None' (texte: 'vendredi prochain')
- [Écart Échéance] Tâche « Prendre en charge le ciblage des annonces sponsorisées. » : calculé='2026-12-01' vs annoté='None' (texte: 'd'ici deux semaines')
- [Écart Échéance] Tâche « Transmettre le bilan prévisionnel au comité de direction. » : calculé='2026-11-30' vs annoté='None' (texte: 'avant la fin du mois')


---
## Évaluation — Modèle : `gemini-2.5-flash` | Prompt : `v4` | Date : `2026-12-27 17:56:56`

| Réunion | Décisions (P / R / F1) | Tâches (P / R / F1) | Exact. Resp. | Exact. Échéance | Hallucinations |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `reunion_01` | 100.0% / 100.0% / **1.00** | 100.0% / 50.0% / **0.67** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_02` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_03` | 100.0% / 100.0% / **1.00** | 100.0% / 50.0% / **0.67** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_04` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_05` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 0.0% | 0.0% (0) |
| `reunion_06` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_07` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| `reunion_08` | 100.0% / 100.0% / **1.00** | 100.0% / 100.0% / **1.00** | 100.0% | 100.0% | 0.0% (0) |
| **GLOBAL (8 réunions)** | **100.0% / 100.0% / 1.00** | **100.0% / 84.2% / 0.91** | **100.0%** | **81.2%** | **0.0% (0)** |

### Analyse détaillée des écarts constatés

#### `reunion_01`
- [Faux Négatif - Tâche] Manquée : « Vérifier les coûts d'infrastructure associés. »
- [Faux Négatif - Tâche] Manquée : « Partager les accès au cluster dès qu'il sera opérationnel. »

#### `reunion_03`
- [Faux Négatif - Tâche] Manquée : « Rédiger le guide des bonnes pratiques de sécurité. »

#### `reunion_05`
- [Écart Échéance] Tâche « Finaliser les visuels publicitaires. » : calculé='2026-11-20' vs annoté='None' (texte: 'vendredi prochain')
- [Écart Échéance] Tâche « Prendre en charge le ciblage des annonces sponsorisées. » : calculé='2026-12-01' vs annoté='None' (texte: 'd'ici deux semaines')
- [Écart Échéance] Tâche « Transmettre le bilan prévisionnel au comité de direction. » : calculé='2026-11-30' vs annoté='None' (texte: 'avant la fin du mois')


---
