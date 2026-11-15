# TAXONOMIA AI

Laboratoire numérique de recherche sur la biodiversité marine : identification, classification, étude évolutive
et recherche d'organismes encore mal connus, connecté aux bases scientifiques de référence.

Plan de développement et audit : document « TAXONOMIA AI — audit et plan de développement » (claude.ai).

## Règles scientifiques appliquées par le code

- Aucun nom n'est inventé : un taxon n'entre au catalogue qu'à partir d'une fiche WoRMS réellement lue.
- Aucune observation n'est inventée : une occurrence garde son identifiant OBIS, son jeu de données et l'enregistrement reçu.
- Chaque lecture d'une source est tracée : URL exacte, empreinte SHA-256 de la réponse, date, exécution.
- Un module pas encore construit est affiché « prévu », jamais rempli d'exemples. Un compteur sans donnée vaut zéro ou « prévu ».
- Les coordonnées des espèces protégées sont floutées (cellules de 1°) pour les visiteurs et les étudiants.
- La reconnaissance par une machine ne remplace ni le taxonomiste ni la description formelle d'une espèce.

## État : phase 1

| Fonction | État |
| --- | --- |
| Comptes, 5 rôles (administrateur, chercheur, taxonomiste, étudiant, visiteur), journal d'audit | Opérationnel, testé |
| Registre des exécutions (file d'attente, worker, empreintes, journal) | Opérationnel, testé |
| Connecteur **WoRMS** : recherche, fiche, classification, synonymes, noms vernaculaires | Écrit d'après la documentation officielle, testé contre un faux serveur |
| Connecteur **OBIS** : occurrences paginées, titres des jeux de données | Écrit d'après la documentation officielle, testé contre un faux serveur |
| Cache des réponses et journal de chaque appel (état des connexions sur le tableau de bord) | Opérationnel, testé |
| Catalogue public, fiche d'espèce, carte des occurrences, protection des espèces sensibles | Opérationnel, testé |
| Tableau de bord : indicateurs comptés en base, carte, alertes, activité, état des sources | Opérationnel, testé |
| Ocean Explorer : occurrences par cellule (2°, 5°, 10°) | Opérationnel ; planification de missions en phase 4 |
| Fichiers scientifiques originaux (dépôt, empreinte, téléchargement) | Opérationnel, stockage local ; stockage d'objets ensuite |
| Multi-Sense, Unknown Life Radar, Species Difference ; GBIF, NCBI, BOLD, FathomNet | Phase 2 |
| Evolutionary Intelligence, Hypothesis Generator, Evidence Vault, rapports | Phase 3 |
| Ocean Mission Planner, TAXONOMIA DEEP | Phase 4 |

> **Premier test réel à faire chez vous.** WoRMS et OBIS n'étaient pas joignables depuis l'environnement de
> développement. Les connecteurs suivent la documentation officielle et sont testés contre des réponses
> construites selon cette documentation, jamais contre les vrais services. Après installation :
> `python -m taxonomia.cli check-sources`, puis un import (`import-taxon 127027`, `import-occurrences 127027`).
> Toute erreur apparaît dans le registre des exécutions et sur le tableau de bord.

## Sources

| Source | Usage | Accès | Conditions |
| --- | --- | --- | --- |
| [WoRMS](https://www.marinespecies.org/rest/) | Référentiel des noms et de la classification | REST, sans clé | Citation obligatoire ; contenu redistribué mis à jour au moins 4 fois par an (alerte sur le tableau de bord après 90 jours) |
| [OBIS](https://api.obis.org) | Occurrences | REST v3, sans clé | Petits sous-ensembles (5 000 par demande au plus) ; licence de chaque jeu de données à citer |
| GBIF, NCBI, BOLD, FathomNet | Phase 2 | Voir `.env.example` | Comptes gratuits pour GBIF et NCBI |

## Structure

```text
taxonomia-ai/
├── docker-compose.yml          base PostGIS, Redis, API, worker, interface
├── .env.example
└── apps/
    ├── api/                    FastAPI (Python 3.12+), SQLAlchemy 2, PostGIS, Alembic
    │   ├── taxonomia/
    │   │   ├── core/           configuration, base, sécurité, provenance, limitation de débit
    │   │   └── modules/
    │   │       ├── accounts/   comptes, sessions, rôles, audit
    │   │       ├── admin/      utilisateurs, journal, état des identifiants
    │   │       ├── runs/       registre des exécutions
    │   │       ├── sources/    bases externes : client HTTP, cache, journal des appels
    │   │       ├── taxonomy/   WoRMS, OBIS, catalogue, floutage
    │   │       ├── files/      fichiers scientifiques originaux
    │   │       ├── dashboard/  indicateurs
    │   │       └── platform/   modules et vocabulaire
    │   ├── migrations/
    │   └── tests/              pytest sur une vraie base PostGIS, faux serveurs WoRMS/OBIS
    └── web/                    Next.js 15, React 19, Tailwind 4, MapLibre
```

## Lancer avec Docker

```bash
cp .env.example .env            # POSTGRES_PASSWORD et JWT_SECRET au minimum
GIT_COMMIT=$(git rev-parse --short=12 HEAD) docker compose up -d --build
docker compose exec api python -m taxonomia.cli create-admin --email vous@exemple.org --name "Votre nom"
docker compose exec api python -m taxonomia.cli check-sources
```

Interface : http://localhost:3000 ; documentation de l'API : http://localhost:3000/api/docs.
Les fichiers Docker n'ont pas pu être exécutés dans l'environnement de développement (Docker Hub inaccessible) :
l'application a été testée en lançant les mêmes services en natif.

## Lancer sans Docker

Prérequis : Python 3.12+, Node.js 20+, PostgreSQL 16 avec PostGIS 3.

```bash
createuser -P taxonomia && createdb -O taxonomia taxonomia
cd apps/api && python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
export DATABASE_URL=postgresql+psycopg://taxonomia:MOTDEPASSE@localhost:5432/taxonomia
alembic upgrade head
python -m taxonomia.cli create-admin --email vous@exemple.org --name "Votre nom"
uvicorn taxonomia.main:app --port 8000
python -m taxonomia.worker            # autre terminal : imports d'occurrences
cd apps/web && npm ci && npm run dev  # http://localhost:3000
```

## Commandes

| Commande | Effet |
| --- | --- |
| `python -m taxonomia.cli create-admin --email ...` | Crée ou promeut un administrateur |
| `python -m taxonomia.cli check-sources` | Interroge WoRMS et OBIS une fois, sans rien enregistrer au catalogue |
| `python -m taxonomia.cli import-taxon APHIA_ID` | Importe une fiche WoRMS (exécution tracée) |
| `python -m taxonomia.cli import-occurrences APHIA_ID --max 1000` | Importe des occurrences OBIS d'un taxon du catalogue |
| `python -m taxonomia.worker [--once]` | Traite la file d'attente |

## Tests

```bash
cd apps/api
TEST_DATABASE_URL=postgresql+psycopg://taxonomia:MOTDEPASSE@localhost:5432/taxonomia_test pytest
ruff check .
cd ../web && npm run lint && npm run build
```

Les tests n'appellent jamais le réseau : WoRMS et OBIS sont remplacés par un faux serveur qui renvoie des taxons
volontairement fictifs (« Testus exemplaris »), jamais présentés comme des données réelles.

## Sécurité

- Mots de passe Argon2id ; jeton d'accès de 15 minutes en mémoire ; jeton de rafraîchissement en cookie `httpOnly`,
  `SameSite=Strict`, à usage unique, révocation de la session en cas de réutilisation.
- Rôles vérifiés à chaque requête côté serveur ; tentatives de connexion limitées ; journal d'audit.
- Identifiants des sources uniquement dans `.env` côté serveur, jamais renvoyés par l'API.
- Fichiers déposés : extensions scientifiques autorisées seulement, taille plafonnée, originaux en lecture seule.

À faire : double authentification des administrateurs, vérification des adresses e-mail, stockage d'objets
compatible S3 avec sauvegarde, sauvegardes automatiques de la base.

## Licences des données

- WoRMS : WoRMS Editorial Board, World Register of Marine Species, https://www.marinespecies.org, doi:10.14284/170.
- OBIS : licence propre à chaque jeu de données (CC0, CC BY ou CC BY-NC) ; citer OBIS et chaque jeu utilisé.
- Fond de carte : Natural Earth (domaine public), via le paquet world-atlas.
