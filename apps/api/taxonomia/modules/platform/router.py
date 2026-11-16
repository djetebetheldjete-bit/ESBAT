"""Informations publiques sur la plateforme : modules et leur état réel, vocabulaire de provenance.

C'est la source unique utilisée par l'interface : un module n'est présenté comme disponible
que s'il l'est ici. Les autres sont affichés « prévus », avec leur phase, sans contenu fictif.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from taxonomia.core.provenance import LABELS_FR, DataNature, KnowledgeStatus, SourceValidation

router = APIRouter(prefix="/platform", tags=["plateforme"])

CURRENT_PHASE = 5


class ModuleInfo(BaseModel):
    key: str
    name: str
    phase: int
    available: bool
    summary: str


_MODULES = [
    ("dashboard", "Dashboard", 1, "Indicateurs comptés dans la base, état des connexions, alertes, activité."),
    ("catalogue", "Catalogue", 1, "Espèces du référentiel WoRMS et leurs occurrences OBIS, avec leurs sources."),
    ("multi-sense", "Multi-Sense", 2,
     "Identification croisant images, vidéos, sons, ADN, morphologie et contexte : espèces candidates, preuves, "
     "incertitude et données manquantes."),
    ("unknown-radar", "Unknown Life Radar", 2,
     "Observations qui ne correspondent pas aux références, avec les explications ordinaires testées d'abord."),
    ("species-difference", "Species Difference", 2,
     "Comparaison documentée avec les espèces les plus proches : morphologie, génétique, distribution, habitat."),
    ("evolutionary", "Evolutionary Intelligence", 3,
     "Arbres de distances génétiques (K2P, Neighbor-Joining), monophylie des espèces, concordance avec la "
     "classification et placement des observations."),
    ("hypotheses", "Hypothesis Generator", 3,
     "D'une observation inhabituelle à un programme de recherche : hypothèses, preuves, protocole."),
    ("ocean-explorer", "Ocean Explorer", 1,
     "Carte des occurrences du catalogue et Ocean Mission Planner : zones, cibles, points de passage, "
     "contrôles avant plongée, approbation par une autre personne."),
    ("lab", "Scientific Laboratory", 3,
     "Exécutions tracées et rejouables, rapports scientifiques relus par une autre personne."),
    ("vault", "Evidence Vault", 3, "Dossier permanent de chaque organisme ou candidat, avec son historique."),
    ("deep", "TAXONOMIA DEEP", 4,
     "Passerelle vers le véhicule (télémétrie, commandes à double autorisation humaine) et suivi des "
     "échantillons, santé du véhicule, poste de pilotage, et laboratoire du prototype : exigences, "
     "nomenclature, essais relus, maintenance."),
]


@router.get("/modules", response_model=list[ModuleInfo])
def modules() -> list[ModuleInfo]:
    return [ModuleInfo(key=k, name=n, phase=p, available=p <= CURRENT_PHASE, summary=d) for k, n, p, d in _MODULES]


@router.get("/vocabulary")
def vocabulary() -> dict:
    """Libellés officiels des statuts, pour un affichage identique partout."""
    def entries(enum_cls):
        return [{"value": e.value, "label": LABELS_FR[e]} for e in enum_cls]

    return {
        "data_nature": entries(DataNature),
        "knowledge_status": entries(KnowledgeStatus),
        "source_validation": entries(SourceValidation),
        "current_phase": CURRENT_PHASE,
    }
