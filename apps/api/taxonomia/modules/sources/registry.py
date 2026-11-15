"""Les bases scientifiques auxquelles TAXONOMIA se connecte, avec leurs conditions d'utilisation.

Une source est « connectée » quand son client est écrit et testé ; les autres sont affichées comme
prévues, avec leur phase. Les liens pointent vers la documentation officielle de chaque fournisseur.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SourceInfo:
    key: str
    name: str
    provider: str
    role: str  # ce que la source apporte à TAXONOMIA
    url: str
    docs_url: str
    terms: str
    citation: str
    phase: int
    connected: bool
    credentials: tuple[str, ...] = ()  # champs de configuration (jamais renvoyés par l'API)
    credentials_optional: bool = True


SOURCES: tuple[SourceInfo, ...] = (
    SourceInfo(
        key="worms", name="WoRMS", provider="World Register of Marine Species (VLIZ)",
        role="Nom valide, auteur, synonymes, classification et noms vernaculaires (AphiaID).",
        url="https://www.marinespecies.org", docs_url="https://www.marinespecies.org/rest/",
        terms="Contenu en libre accès, citation obligatoire ; un contenu redistribué doit être mis à jour "
              "au moins quatre fois par an (https://marinespecies.org/usersrequest.php).",
        citation="WoRMS Editorial Board ({year}). World Register of Marine Species. "
                 "Available from https://www.marinespecies.org at VLIZ. Accessed {date}. doi:10.14284/170",
        phase=1, connected=True,
    ),
    SourceInfo(
        key="obis", name="OBIS", provider="Ocean Biodiversity Information System (IOC-UNESCO)",
        role="Occurrences d'espèces marines publiées par des jeux de données scientifiques.",
        url="https://obis.org", docs_url="https://api.obis.org",
        terms="API pour de petits sous-ensembles ; chaque jeu de données a sa propre licence (CC0, CC BY "
              "ou CC BY-NC) et doit être cité. Gros volumes : export GeoParquet d'OBIS.",
        citation="OBIS ({year}). Ocean Biodiversity Information System. Intergovernmental Oceanographic "
                 "Commission of UNESCO. https://obis.org. Accessed {date}. Citer aussi chaque jeu de données.",
        phase=1, connected=True,
    ),
    SourceInfo(
        key="gbif", name="GBIF", provider="Global Biodiversity Information Facility",
        role="Occurrences mondiales et référentiel de noms, complément d'OBIS.",
        url="https://www.gbif.org", docs_url="https://techdocs.gbif.org/en/openapi/",
        terms="Recherche sans compte ; téléchargements volumineux avec un compte GBIF ; débit non garanti "
              "(erreur 429). Licence propre à chaque jeu de données.",
        citation="GBIF.org ({year}). Citer le DOI de chaque téléchargement.",
        phase=2, connected=True, credentials=("gbif_username", "gbif_password"),
    ),
    SourceInfo(
        key="ncbi", name="NCBI", provider="National Center for Biotechnology Information",
        role="Séquences de référence GenBank (COI) et comparaison BLAST.",
        url="https://www.ncbi.nlm.nih.gov", docs_url="https://www.ncbi.nlm.nih.gov/books/NBK25497/",
        terms="3 requêtes par seconde sans clé, 10 avec une clé gratuite ; gros travaux la nuit ou le "
              "week-end. BLAST a ses propres règles d'usage.",
        citation="Citer chaque numéro d'accession GenBank utilisé.",
        phase=2, connected=True, credentials=("ncbi_api_key",),
    ),
    SourceInfo(
        key="bold", name="BOLD", provider="Barcode of Life Data System (Université de Guelph)",
        role="Codes-barres ADN et regroupements BIN.",
        url="https://boldsystems.org", docs_url="https://boldsystems.org/?p=21743",
        terms="API publique : résolution des termes, requête (jeton valable 24 h), téléchargement par lots de "
              "1 000 ; 1 000 000 d'enregistrements par requête au plus. Pas de moteur d'identification dans l'API.",
        citation="Citer BOLD et les identifiants de processus (processid) utilisés.",
        phase=2, connected=True,
    ),
    SourceInfo(
        key="fathomnet", name="FathomNet", provider="MBARI",
        role="Images sous-marines annotées (concepts, cadres de délimitation).",
        url="https://database.fathomnet.org", docs_url="https://fathomnet-py.readthedocs.io/",
        terms="Licence choisie par chaque contributeur, par image et par annotation ; citation et usage "
              "conforme aux Objectifs de développement durable des Nations unies.",
        citation="Katija et al. (2022), FathomNet, Scientific Reports, et la licence de chaque image.",
        phase=2, connected=True,
    ),
)


def source(key: str) -> SourceInfo:
    for s in SOURCES:
        if s.key == key:
            return s
    raise KeyError(key)
