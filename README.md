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

## État : phases 1 à 5 (logiciel)

| Fonction | État |
| --- | --- |
| Comptes, 5 rôles (administrateur, chercheur, taxonomiste, étudiant, visiteur), journal d'audit | Opérationnel, testé |
| Registre des exécutions (file d'attente, worker, empreintes, journal) | Opérationnel, testé |
| Connecteur **WoRMS** : recherche, fiche, classification, synonymes, noms vernaculaires | Écrit d'après la documentation officielle, testé contre un faux serveur |
| Connecteur **OBIS** : occurrences paginées, titres des jeux de données | Écrit d'après la documentation officielle, testé contre un faux serveur |
| Cache des réponses et journal de chaque appel (état des connexions sur le tableau de bord) | Opérationnel, testé |
| Catalogue public, fiche d'espèce, carte des occurrences, protection des espèces sensibles | Opérationnel, testé |
| Tableau de bord : indicateurs comptés en base, carte, alertes, activité, état des sources | Opérationnel, testé |
| Ocean Explorer : occurrences par cellule (2°, 5°, 10°) | Opérationnel |
| Fichiers scientifiques originaux (dépôt, empreinte, téléchargement) | Opérationnel, stockage local ; stockage d'objets ensuite |
| Connecteurs **GBIF** (rapprochement de noms, occurrences), **NCBI** (séquences GenBank, BLAST), **BOLD** (codes-barres), **FathomNet** (images de référence) | Écrits d'après la documentation et les clients officiels, testés contre de faux serveurs |
| **Multi-Sense** : observation (médias, position, profondeur, température, salinité, morphologie, ADN), espèces candidates, ligne de preuve par ligne de preuve, données manquantes, validation par un taxonomiste autre que l'auteur | Opérationnel, testé ; analyse automatique des images non disponible (aucun modèle validé) |
| **Unknown Life Radar** : signalement des observations non expliquées, explications ordinaires testées (qualité, pseudogène, références, variation interne), niveaux N0 à N4, relecture | Opérationnel, testé |
| **Species Difference** : classification, milieu, répartition, profondeurs, divergence génétique et écart entre espèces | Opérationnel, testé ; morphologie non disponible (aucune base de caractères) |
| **Evolutionary Intelligence** : arbre de distances (K2P, Neighbor-Joining) sur les séquences enregistrées, monophylie de chaque espèce, concordance avec la classification, placement des observations, Newick | Opérationnel, testé ; arbre de distances, pas une phylogénie par maximum de vraisemblance |
| **Hypothesis Generator** : hypothèses produites par règles explicites à partir des preuves enregistrées ; rien n'est proposé quand les preuves manquent | Opérationnel, testé |
| **Evidence Vault** : dossiers (observations, fichiers et empreintes, séquences, analyses, hypothèses, résultats, références DOI, validations, chercheurs, historique), décision sur une hypothèse par une autre personne et seulement au vu d'un résultat enregistré, clôture | Opérationnel, testé ; historiques protégés en base par des déclencheurs PostgreSQL |
| **Rapport scientifique** PDF et export JSON, mention « BROUILLON — non relu » tant qu'une autre personne n'a pas relu, relecture annulée par toute modification (empreinte SHA-256) | Opérationnel, testé |
| **Ocean Mission Planner** : zone, profondeurs, cibles, points de passage ; préparation calculée sur le catalogue (occurrences, cellules sans données, profondeurs publiées, observations et radar) ; approbation par une autre personne ; 9 contrôles avant plongée signés (sécurité signée par un autre que l'auteur) ; véhicule réel exigé pour passer à « prête » | Opérationnel, testé ; bathymétrie, météo et aires protégées non connectées (signalées) |
| **Passerelle TAXONOMIA DEEP** : registre des véhicules, clé par véhicule (empreinte seule conservée), télémétrie validée message par message (GNSS refusé sous 1 m, incertitude exigée en plongée), commandes en boîte aux lettres : catalogue fermé, motif écrit, double autorisation pour les actionneurs, expiration, refus possible par le véhicule | Opérationnel, testé contre un client de test ; aucun véhicule réel enregistré |
| **Poste de pilotage** (`/deep/console`) : flux vidéo déclarés par véhicule (HLS, MJPEG, WebRTC WHEP, adresses https), instruments tirés du dernier message reçu, état de la liaison, fonctions par classe (information, caméras et éclairage, navigation, prélèvement), médias transmis conservés comme fichiers originaux et convertibles en observation | Opérationnel, testé contre un client de test ; aucun flux réel déclaré |
| **Échantillons** : étiquette, type, position et source, profondeur, conservation, autorisation, chaîne de conservation ajout seul | Opérationnel, testé |
| **Santé du véhicule** (`/deep/sante`) : rapports par sous-système transmis par la passerelle, niveau déclaré par le véhicule ou seuils justifiés par l'équipe (aucun seuil par défaut), courbes, alertes à chaque changement d'état, prise en compte écrite | Opérationnel, testé contre un client de test |
| **Laboratoire du prototype** (`/deep/prototype`, phase 5) : exigences validées par une autre personne, nomenclature et budget par devise (coût avec sa source), essais planifiés puis relus qui vérifient les exigences, profondeur d'emploi fixée seulement d'après un essai en caisson relu, journal de maintenance, avancement déduit | Opérationnel, testé ; vide tant que l'équipe n'a rien saisi |
| Construction et essais physiques de TAXONOMIA DEEP | À mener par l'équipe, suivis dans le laboratoire du prototype |

### Méthodes de la phase 2

- **Comparaison de séquences** : alignement local (Smith-Waterman, Biopython), identité et couverture toujours
  affichées ensemble. Seuils indicatifs : 98 % d'identité sur 80 % de la séquence soutient un candidat ;
  95 à 98 % laisse l'espèce non tranchée ; moins de 95 % contredit. Ils varient selon les groupes.
- **Multi-Sense** ne calcule aucune probabilité : chaque ligne de preuve (ADN, répartition, profondeur,
  morphologie, images) soutient, est compatible, contredit ou n'est pas évaluée. Le meilleur niveau possible est
  « étayée, à confirmer par un taxonomiste ».
- **Unknown Life Radar** : signalement sous 97 % d'identité avec toutes les références, ou hors répartition pour
  tous les candidats. Le pseudogène est testé par traduction dans les 3 cadres (codes mitochondriaux 2 et 5).
  N3 exige un second marqueur ou spécimen, N4 une relecture ; le mot « nouvelle espèce » n'est jamais employé.
- **Species Difference** : écart génétique entre espèces (« barcoding gap », Meyer et Paulay 2005).
- Le marqueur importé est le COI (animaux) : algues, éponges et coraux demandent d'autres marqueurs (à venir).

### Règles de la phase 4

- La plateforme ne pilote rien : elle dépose des commandes autorisées que le véhicule relève, et le véhicule
  peut refuser. Son système de sécurité indépendant (lest largable, remontée, arrêt des actionneurs) ne dépend
  d'aucune commande.
- Pas de GPS ni de radio sous l'eau : en plongée, position par acoustique (USBL, LBL) ou centrale inertielle et
  loch Doppler, avec incertitude ; liaison par modem acoustique, intermittente.
- Les journaux de mission, contrôles, commandes, télémétrie et chaîne de conservation sont protégés en base.

### Méthodes de la phase 3

- **Distances** : Kimura à deux paramètres (Kimura 1980) sur l'alignement local de chaque paire, positions
  ACGT seulement ; au moins 300 positions comparées, sinon la séquence est retirée et la raison affichée.
- **Arbre** : Neighbor-Joining (Saitou et Nei 1987, Biopython), enraciné au point médian, 80 séquences au plus.
  Une espèce est monophylétique si aucune référence d'une autre espèce ne tombe dans son groupe ; une observation
  placée dans un groupe n'est pas une identification.
- **Hypothèses** : règles écrites dans `modules/vault/hypotheses.py`, sans modèle de langage. La « lignée non
  décrite » n'est proposée qu'au niveau N2 du radar et reste une hypothèse.
- **Historiques** : `observation_events`, `dossier_events` et `hypothesis_results` refusent toute modification
  ou suppression (seule exception : une clé étrangère remise à NULL quand un compte ou un fichier disparaît).

> **Premier test réel à faire chez vous.** WoRMS et OBIS n'étaient pas joignables depuis l'environnement de
> développement. Les connecteurs suivent la documentation officielle et sont testés contre des réponses
> construites selon cette documentation, jamais contre les vrais services. Il en va de même pour GBIF, NCBI,
> BOLD et FathomNet. Après installation :
> `python -m taxonomia.cli check-sources`, puis un import (`import-taxon 127027`, `import-occurrences 127027`).
> Toute erreur apparaît dans le registre des exécutions et sur le tableau de bord.

## Sources

| Source | Usage | Accès | Conditions |
| --- | --- | --- | --- |
| [WoRMS](https://www.marinespecies.org/rest/) | Référentiel des noms et de la classification | REST, sans clé | Citation obligatoire ; contenu redistribué mis à jour au moins 4 fois par an (alerte sur le tableau de bord après 90 jours) |
| [OBIS](https://api.obis.org) | Occurrences | REST v3, sans clé | Petits sous-ensembles (5 000 par demande au plus) ; licence de chaque jeu de données à citer |
| [GBIF](https://techdocs.gbif.org/en/openapi/) | Rapprochement des noms, occurrences | REST v1, sans compte pour la recherche | Débit non garanti ; doublons possibles avec OBIS |
| [NCBI E-utilities](https://www.ncbi.nlm.nih.gov/books/NBK25497/) | Séquences COI de GenBank | REST, clé gratuite facultative | 3 requêtes/s sans clé, 10 avec (`NCBI_API_KEY`), respecté par le client |
| [NCBI BLAST](https://blast.ncbi.nlm.nih.gov/Blast.cgi) | Comparaison à toute la base nucléotidique | API d'URL | Une requête toutes les 10 s, une interrogation par minute et par recherche : un seul worker |
| [BOLD v5](https://boldsystems.org/?p=21743) | Codes-barres ADN (BCDM) | REST en trois étapes, comme le client officiel BOLDconnectR | Pas de moteur d'identification dans l'API |
| [FathomNet](https://fathomnet-py.readthedocs.io/) | Images sous-marines annotées | REST, comme le client officiel fathomnet-py | Licence propre à chaque image ; adresses des contributeurs jamais conservées |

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
    │   │       ├── taxonomy/   WoRMS, OBIS, GBIF, FathomNet, catalogue, floutage
│   │       ├── genetics/   séquences GenBank et BOLD, BLAST, alignements
│   │       ├── observations/ Multi-Sense et Unknown Life Radar
│   │       ├── difference/ Species Difference Engine
    │   │       ├── evolution/  arbres de distances (K2P, Neighbor-Joining)
    │   │       ├── vault/      Evidence Vault, hypothèses, rapport PDF
    │   │       ├── missions/   Ocean Mission Planner
    │   │       ├── deep/       véhicules, passerelle, poste de pilotage, santé, échantillons
    │   │       ├── prototype/  exigences, nomenclature, essais, maintenance (phase 5)
    │   │       ├── files/      fichiers scientifiques originaux
    │   │       ├── dashboard/  indicateurs
    │   │       └── platform/   modules et vocabulaire
    │   ├── migrations/
    │   └── tests/              pytest sur une vraie base PostGIS, faux serveurs WoRMS/OBIS
    └── web/                    Next.js 15, React 19, Tailwind 4, MapLibre
```

## Mettre en ligne sur Render

Le fichier `render.yaml` décrit l'hébergement : base PostgreSQL (PostGIS), API avec worker intégré et disque pour
les fichiers originaux, interface. Coût fixe prévu de 17 $ par mois (détail dans le fichier). L'offre gratuite
n'est pas retenue pour l'API : son système de fichiers est effacé à chaque redémarrage, ce qui perdrait les
fichiers originaux.

Le workflow GitHub `verification` (à chaque envoi sur `main`) rejoue cette configuration sans rien déployer :
tests sur PostGIS, schéma officiel de `render.yaml`, construction des images, démarrage en production,
persistance des fichiers, worker intégré, et test réel des six sources (`python -m taxonomia.cli verify-sources`).

Rien n'est créé sans application explicite du Blueprint dans le tableau de bord Render. Ensuite : créer
l'administrateur et lancer `check-sources` depuis le shell de l'API.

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

La plateforme ne contient aucune donnée simulée : tout ce qu'elle affiche vient des bases externes ou des
saisies des utilisateurs. Les données fictives n'existent que dans `apps/api/tests/`.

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
