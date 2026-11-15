"""Vocabulaire de provenance commun à toute la plateforme.

Deux axes distincts :
- la NATURE d'une donnée (d'où elle vient, comment elle a été produite) ;
- le STATUT d'une connaissance produite par TAXONOMIA (signal → résultat validé).

Ces valeurs sont stockées telles quelles en base (contraintes CHECK) et renvoyées par l'API.
"""

import enum


class DataNature(str, enum.Enum):
    OBSERVATION = "observation"  # occurrence, spécimen, image, mesure de terrain
    HISTORIQUE = "historique"  # observation ancienne (collection, littérature)
    INTERPOLEE = "interpolee"  # valeur reconstruite à partir d'observations
    SIMULATION = "simulation"  # sortie de modèle numérique
    PREVISION = "prevision"  # simulation portant sur une date future
    REFERENTIEL = "referentiel"  # référentiel taxonomique (WoRMS) ou géographique
    INFERENCE_IA = "inference_ia"  # proposition d'un modèle d'IA : jamais une identification confirmée


class KnowledgeStatus(str, enum.Enum):
    SIGNAL = "signal"
    HYPOTHESE = "hypothese"
    RESULTAT_TESTE = "resultat_teste"
    RESULTAT_VALIDE = "resultat_valide"  # attribuable uniquement par un humain habilité
    REJETE = "rejete"


class SourceValidation(str, enum.Enum):
    VALIDE_FOURNISSEUR = "valide_fournisseur"
    CONTROLE_TAXONOMIA = "controle_taxonomia"
    NON_VALIDE = "non_valide"


LABELS_FR = {
    DataNature.OBSERVATION: "Observation réelle",
    DataNature.HISTORIQUE: "Donnée historique",
    DataNature.INTERPOLEE: "Donnée interpolée",
    DataNature.SIMULATION: "Simulation",
    DataNature.PREVISION: "Prévision",
    DataNature.REFERENTIEL: "Référentiel",
    DataNature.INFERENCE_IA: "Proposition de l'IA",
    KnowledgeStatus.SIGNAL: "Signal",
    KnowledgeStatus.HYPOTHESE: "Hypothèse scientifique",
    KnowledgeStatus.RESULTAT_TESTE: "Résultat testé",
    KnowledgeStatus.RESULTAT_VALIDE: "Résultat validé",
    KnowledgeStatus.REJETE: "Rejeté",
    SourceValidation.VALIDE_FOURNISSEUR: "Validée par le fournisseur",
    SourceValidation.CONTROLE_TAXONOMIA: "Contrôlée par TAXONOMIA",
    SourceValidation.NON_VALIDE: "Non validée",
}


def check_in(column: str, enum_cls: type[enum.Enum]) -> str:
    """Expression SQL CHECK limitant une colonne aux valeurs d'une énumération."""
    values = ", ".join(f"'{e.value}'" for e in enum_cls)
    return f"{column} IN ({values})"
