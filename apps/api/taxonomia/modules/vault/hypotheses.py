"""Scientific Hypothesis Generator : transformer une observation inhabituelle en programme de recherche.

Les hypothèses sont produites par des RÈGLES explicites appliquées aux preuves déjà enregistrées
(analyse Multi-Sense, dossier du radar), et non par un modèle de langage : chaque élément « pour »,
« contre » ou « manquant » renvoie à une ligne de preuve existante. Quand les preuves ne suffisent pas,
le générateur le dit et ne propose rien.

Règles :
  - un candidat Multi-Sense non contredit → « l'organisme appartient à {espèce} » (3 au plus) ;
  - observation signalée par le radar →
      « artefact de séquence » si un test d'artefact n'est pas écarté ;
      « espèce déjà décrite mais absente des bases de séquences » (explication la plus fréquente d'un écart) ;
      « population divergente d'une espèce connue » si la variation interne n'est pas écartée ;
      « lignée non décrite » seulement au niveau N2, présentée comme hypothèse à vérifier, jamais comme
      une découverte : elle exige spécimens de référence, plusieurs marqueurs et description formelle.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.modules.observations.models import Observation, RadarCandidate
from taxonomia.modules.runs.models import Run

POS, NEG = {"soutient", "compatible"}, {"contredit"}
LINE = {"adn": "ADN (COI)", "repartition": "Répartition", "profondeur": "Profondeur", "morphologie": "Morphologie",
        "images": "Images"}


def _candidate_hypothesis(c: dict) -> dict:
    lines = c["lines"]
    name = c["name"]
    return {
        "kind": "appartenance",
        "statement": f"L'organisme observé appartient à l'espèce {name}.",
        "evidence_for": [f"{LINE[ln['key']]} : {ln['detail']}" for ln in lines if ln["result"] in POS],
        "evidence_against": [f"{LINE[ln['key']]} : {ln['detail']}" for ln in lines if ln["result"] in NEG],
        "missing": [f"{LINE[ln['key']]} : {ln['detail']}" for ln in lines if ln["result"] == "non_evalue"],
        "analyses": [f"Comparer la morphologie à la description originale de {name} et aux spécimens de référence.",
                     "Comparer les photographies aux images de référence (FathomNet) et aux collections.",
                     "Séquencer un second marqueur adapté au groupe (par exemple 16S, 18S ou 28S)."],
        "protocol": ["Faire examiner le spécimen ou ses médias par un taxonomiste du groupe.",
                     f"Relever les caractères diagnostiques de {name} cités dans la littérature et les mesurer.",
                     "Enregistrer chaque résultat dans ce dossier, avec la référence utilisée.",
                     "Conclure seulement si les caractères diagnostiques et l'ADN concordent."],
    }


def generate(db: Session, obs: Observation) -> dict:
    """Propositions d'hypothèses pour une observation, ou explication de leur absence."""
    run = db.get(Run, obs.last_analysis_run_id) if obs.last_analysis_run_id else None
    res = ((run.outputs or {}).get("results") if run else None) or None
    if res is None:
        return {"sufficient": False, "hypotheses": [],
                "reason": "Aucune analyse Multi-Sense pour cette observation : lancez-la avant de formuler des "
                          "hypothèses."}
    radar = db.scalar(select(RadarCandidate).where(RadarCandidate.observation_id == obs.id))
    out = []
    usable = [c for c in res["candidates"] if c["level"] not in ("contredite", "insuffisante")][:3]
    for c in usable:
        out.append(_candidate_hypothesis(c))

    if radar:
        checks = {c["key"]: c for c in radar.checks}
        for_divergence = list(radar.reasons)
        art = [c for c in radar.checks if c["key"] in ("qualite", "traduction") and c["result"] != "ecartee"]
        if art:
            out.append({
                "kind": "artefact",
                "statement": "L'écart observé vient d'un artefact (qualité de séquence, pseudogène, contamination).",
                "evidence_for": [f"{c['label']} : {c['detail']}" for c in art],
                "evidence_against": [f"{c['label']} : {c['detail']}" for c in radar.checks
                                     if c["key"] in ("qualite", "traduction") and c["result"] == "ecartee"],
                "missing": ["Chromatogrammes bruts et séquençage dans les deux sens."],
                "analyses": ["Réextraire l'ADN et reséquencer dans les deux sens.",
                             "Vérifier les chromatogrammes et rechercher des pics doubles."],
                "protocol": ["Reséquencer le même extrait puis un second extrait du spécimen.",
                             "Comparer les nouvelles séquences à la première ; enregistrer les résultats ici."],
            })
        ref = checks.get("references")
        out.append({
            "kind": "non_sequencee",
            "statement": "L'organisme appartient à une espèce déjà décrite mais absente des bases de séquences "
                         "(GenBank, BOLD).",
            "evidence_for": for_divergence + ([f"{ref['label']} : {ref['detail']}"] if ref else []),
            "evidence_against": [],
            "missing": ["Liste des espèces décrites du genre ou de la famille, et lesquelles sont séquencées."],
            "analyses": ["Lister dans WoRMS les espèces acceptées du genre et de la famille ; repérer celles sans "
                         "séquence publiée.",
                         "Comparer le spécimen aux descriptions originales de ces espèces non séquencées."],
            "protocol": ["Établir la liste des espèces non séquencées compatibles (répartition, profondeur).",
                         "Examiner leurs descriptions et, si possible, leurs spécimens types.",
                         "Enregistrer pour chacune la conclusion et la référence consultée."],
        })
        intra = checks.get("intraspecifique")
        if intra and intra["result"] != "ecartee":
            out.append({
                "kind": "population",
                "statement": "L'organisme appartient à une population divergente d'une espèce connue.",
                "evidence_for": [f"{intra['label']} : {intra['detail']}"],
                "evidence_against": [],
                "missing": ["Séquences de la même espèce provenant de plusieurs régions."],
                "analyses": ["Comparer à des séquences de l'espèce issues de toute son aire de répartition.",
                             "Construire un arbre avec ces séquences (Evolutionary Intelligence)."],
                "protocol": ["Importer les séquences de référence de l'espèce et construire l'arbre.",
                             "Vérifier si l'observation se range parmi les séquences de l'espèce."],
            })
        if radar.level == "N2":
            out.append({
                "kind": "lignee_non_decrite",
                "statement": "L'organisme représente une lignée non décrite. Hypothèse à vérifier : ce n'est pas "
                             "une découverte confirmée.",
                "evidence_for": for_divergence + [f"Niveau du radar : {radar.level}. {radar.level_reason}"],
                "evidence_against": ["Une espèce décrite mais non séquencée reste une explication plus simple, "
                                     "à écarter d'abord."],
                "missing": [c["label"] for c in radar.checks if c["result"] == "non_testee"] +
                           ["Spécimen de référence déposé dans une collection."],
                "analyses": ["Séquencer au moins un second marqueur et un second spécimen.",
                             "Examen morphologique complet par un taxonomiste du groupe.",
                             "Arbre multi-marqueurs avec les espèces proches."],
                "protocol": ["Collecter d'autres spécimens dans la même zone (planification de mission).",
                             "Déposer un spécimen de référence dans une collection reconnue.",
                             "Réunir morphologie, plusieurs marqueurs, répartition ; faire relire par des pairs.",
                             "Seule une description publiée conforme au code de nomenclature peut nommer une "
                             "espèce."],
            })

    if not out:
        return {"sufficient": False, "hypotheses": [],
                "reason": "Les preuves enregistrées ne permettent aucune hypothèse étayée : tous les candidats sont "
                          "contredits ou sans données, et l'observation n'est pas signalée par le radar. Complétez "
                          "les données manquantes indiquées par Multi-Sense."}
    for h in out:
        h["generated_from"] = {"run_id": str(run.id), "radar_level": radar.level if radar else None,
                               "rules": "Règles du générateur d'hypothèses TAXONOMIA (version 1)"}
    return {"sufficient": True, "hypotheses": out, "reason": None}
