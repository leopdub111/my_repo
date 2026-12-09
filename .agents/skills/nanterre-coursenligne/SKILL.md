---
name: nanterre-coursenligne
description: >-
  Utiliser ce skill lorsque l'utilisateur demande d'accéder à son espace Coursenligne
  de l'Université Paris Nanterre, de synthétiser ses devoirs, de générer un calendrier,
  d'agréger ses documents de cours ou de réaliser toute tâche annexe sur ses cours.
  Toutes les sorties doivent être rédigées dans un document .docx.
---

# Agent Coursenligne — Université Paris Nanterre

Ce skill guide l'utilisation du serveur MCP `nanterre-coursenligne` (et de la CLI `nanterre-agent`).

## Règle impérative de format

Toutes les sorties finales destinées à l'utilisateur (synthèse des devoirs, calendrier,
agrégation de documents, fiches de révision, bilans) **doivent être rédigées dans un
document `.docx`** enregistré dans `OUTPUT_DIR` (par défaut `./output/`).

## Procédure recommandée

1. **Vérifier l'état de connexion** avec l'outil MCP `status_connexion` (ou `nanterre-agent status`).
   - Si aucune source (`MOODLE_TOKEN`, session Playwright sauvegardée, ou `MOODLE_ICAL_URL`) n'est active,
     inviter l'utilisateur à exécuter `connecter_cas_mfa` (ou `nanterre-agent login`) pour valider
     le CAS + MFA de Paris Nanterre une première fois.
2. **Synthèse des devoirs** : appeler `synthese_devoirs_docx` pour produire `synthese_devoirs.docx`.
3. **Calendrier** : appeler `generer_calendrier_docx` pour produire `calendrier_devoirs.docx`.
4. **Agrégation des documents de cours** : appeler `agreger_documents_cours_docx` pour télécharger
   les ressources classées par matière/section et produire `documents_agreges.docx`.
5. **Tâches annexes (fiches de révision, résumés ciblés, QCM)** :
   - Lire les documents locaux téléchargés avec `lire_document_local`.
   - Rédiger le résultat final dans un `.docx` structuré via `generer_rapport_docx`.
