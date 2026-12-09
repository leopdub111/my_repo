# Agent Coursenligne — Université Paris Nanterre

Serveur **MCP (Model Context Protocol)** et scripts Python hybrides permettant à un assistant IA (Antigravity, Claude Desktop, Cursor) ou à l'utilisateur en ligne de commande d'accéder à **Coursenligne Paris Nanterre** (`https://coursenligne.parisnanterre.fr`), de produire :

1. **Une synthèse priorisée des devoirs à rendre** au format `.docx`
2. **Un calendrier mensuel et chronologique** au format `.docx` (avec export `.ics` optionnel)
3. **Une agrégation organisée des documents de cours** (téléchargement par matière/section + compilation avec extraits) au format `.docx`
4. **Des rapports sur mesure pour vos tâches annexes** (fiches de révision, résumés de PDF/cours, bilans) au format `.docx`

> **Contrainte centrale :** toutes les sorties produites par l'agent sont rédigées dans des documents **Word (`.docx`)**.

---

## Architecture hybride (compatible MFA Paris Nanterre)

Le CAS de l'Université Paris Nanterre (`cas.parisnanterre.fr`) impose la double authentification (**MFA**). L'agent combine donc trois mécanismes complémentaires :

| Mode | Configuration | Usage |
| :--- | :--- | :--- |
| **1. API Moodle (Token)** | `MOODLE_TOKEN` dans `.env` | Accès rapide sans navigateur aux cours, devoirs, statuts de remise, calendrier et fichiers. |
| **2. Session Playwright (CAS + MFA)** | `nanterre-agent login` (ou outil MCP `connecter_cas_mfa`) | Ouvre Chromium une fois pour que vous validiez votre identifiant + MFA. La session (`storage_state.json`) est réutilisée automatiquement ensuite. |
| **3. Flux iCal (`.ics`)** | `MOODLE_ICAL_URL` ou `--ical fichier.ics` | Complément léger pour récupérer ou croiser les échéances du calendrier Moodle. |

---

## Installation

```bash
git clone https://github.com/leopdub111/my_repo.git
cd my_repo

python3 -m venv .venv
source .venv/bin/activate
pip install -e .

# Pour la connexion CAS + MFA via navigateur :
playwright install chromium
```

Copiez ensuite `.env.example` vers `.env` et renseignez vos paramètres :

```bash
cp .env.example .env
```

---

## Connexion à Coursenligne

### Option A — Via Playwright (gère le CAS + MFA)

```bash
nanterre-agent login
```

Une fenêtre Chromium s'ouvre sur `coursenligne.parisnanterre.fr`. Connectez-vous avec vos identifiants Nanterre et validez votre MFA. Une fois arrivé sur votre tableau de bord Moodle, la session est sauvegardée dans `./session/storage_state.json`.

### Option B — Via Token Moodle (`MOODLE_TOKEN`)

Sur Coursenligne, si les clés de sécurité sont activées pour votre compte :
1. Allez dans **Préférences > Clés de sécurité** (ou connectez l'application Moodle Mobile).
2. Copiez le jeton dans `MOODLE_TOKEN` dans votre fichier `.env`.

### Option C — Flux iCal (`MOODLE_ICAL_URL`)

Dans Coursenligne : **Calendrier > Exporter le calendrier > Obtenir l'URL du calendrier**, puis collez l'URL dans `MOODLE_ICAL_URL`.

Vérifiez à tout moment votre configuration :

```bash
nanterre-agent status
```

---

## Utilisation en tant que serveur MCP (Antigravity / Claude / Cursor)

Ajoutez la configuration suivante dans votre fichier MCP (pour Antigravity : `~/.gemini/config/mcp_config.json`, voir aussi [`examples/mcp_config.json`](./examples/mcp_config.json)) :

```json
{
  "mcpServers": {
    "nanterre-coursenligne": {
      "command": "/chemin/vers/my_repo/.venv/bin/python",
      "args": ["-m", "nanterre_agent.mcp_server"],
      "env": {
        "PYTHONPATH": "/chemin/vers/my_repo/src"
      }
    }
  }
}
```

### Outils MCP exposés

- `status_connexion` : vérifie les modes d'authentification disponibles.
- `connecter_cas_mfa` : lance le navigateur Playwright pour valider le CAS + MFA.
- `lister_cours` : liste les cours suivis et génère `liste_cours.docx`.
- `synthese_devoirs_docx` : génère `synthese_devoirs.docx` (tableau de bord, priorités en retard / urgent ≤ 3j / cette semaine, détail par cours).
- `generer_calendrier_docx` : génère `calendrier_devoirs.docx` (grilles mensuelles + planning chronologique).
- `agreger_documents_cours_docx` : télécharge les documents dans `./downloads/<Cours>/<Section>/` et rédige `documents_agreges.docx`.
- `lire_document_local` : extrait le texte d'un PDF/DOCX/TXT téléchargé pour vos tâches annexes.
- `generer_rapport_docx` : rédige n'importe quel document `.docx` personnalisé (fiche de révision, synthèse, plan de travail).

Un skill Antigravity prêt à l'emploi est également inclus dans [`.agents/skills/nanterre-coursenligne/SKILL.md`](./.agents/skills/nanterre-coursenligne/SKILL.md).

---

## Utilisation en ligne de commande (CLI)

```bash
# Synthèse des devoirs -> ./output/synthese_devoirs.docx
nanterre-agent devoirs

# Calendrier -> ./output/calendrier_devoirs.docx
nanterre-agent calendrier

# Agrégation des documents de cours -> ./downloads/ + ./output/documents_agreges.docx
nanterre-agent agreger

# Filtrer sur une matière précise
nanterre-agent agreger --course "Droit"
nanterre-agent devoirs --course "Informatique"
```

---

## Tests

```bash
pytest -v
```
