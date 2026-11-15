"""Unknown Life Radar : repérer les observations qui ne correspondent pas aux références publiées.

Une observation est signalée quand sa séquence s'écarte de toutes les références comparées, ou quand
tous les candidats évalués sont hors de leur répartition publiée. Un signalement n'est JAMAIS présenté
comme une nouvelle espèce : les explications ordinaires sont testées d'abord, et le niveau de confiance
dit ce qui reste à vérifier.

Explications testées :
  - qualité de la séquence (longueur, bases ambiguës) ;
  - pseudogène ou erreur de séquençage : traduction de la séquence dans les 3 cadres de lecture avec les
    codes génétiques mitochondriaux des vertébrés (table 2) et des invertébrés (table 5) ; un gène COI
    fonctionnel ne doit pas contenir de codon stop interne ;
  - base de référence incomplète (moins de 5 séquences publiées pour les candidats) ;
  - variation à l'intérieur de l'espèce la plus proche (divergence de l'observation comparée à la plus
    grande divergence observée entre les références de cette espèce).
Explications non testables automatiquement : stade de développement, variation morphologique,
erreur d'identification des références chez le fournisseur, confirmation par un second marqueur.

Niveaux : N0 artefact possible ; N1 explication ordinaire possible ; N2 écart persistant après les tests
disponibles ; N3 exige en plus un second marqueur ou un second spécimen concordant (non disponible
automatiquement) ; N4 n'est attribué que par la relecture d'un taxonomiste. Le mot « découverte »
n'est jamais employé.
"""

from itertools import combinations

from Bio.Seq import Seq
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.modules.genetics.models import ReferenceSequence
from taxonomia.modules.genetics.sequences import compare, pc, quality
from taxonomia.modules.observations.models import Observation, RadarCandidate
from taxonomia.modules.runs.service import RunRecorder

DIVERGENCE_FLAG = 0.97  # identité maximale sous laquelle l'observation est signalée
MIN_REFS = 5
MAX_INTRA_REFS = 20


def _check(key: str, label: str, result: str, detail: str) -> dict:
    return {"key": key, "label": label, "result": result, "detail": detail}


def translation_check(seq: str) -> dict:
    label = "Pseudogène ou erreur de séquençage (codons stop)"
    s = "".join(c for c in seq if c in "ACGT")
    if len(s) < 150:
        return _check("traduction", label, "non_testee", "Séquence trop courte pour une traduction fiable.")
    for table in (2, 5):
        for frame in range(3):
            sub = s[frame:]
            sub = sub[: len(sub) - len(sub) % 3]
            protein = str(Seq(sub).translate(table=table))
            if "*" not in protein[:-1]:
                code = "vertébrés" if table == 2 else "invertébrés"
                return _check("traduction", label, "ecartee",
                              f"Cadre de lecture {frame + 1} sans codon stop interne (code mitochondrial des {code}).")
    return _check("traduction", label, "artefact_possible",
                  "Codons stop internes dans les 3 cadres et les deux codes mitochondriaux : pseudogène nucléaire "
                  "(NUMT), contamination ou erreur de séquençage possibles.")


def _intra_divergence(refs: list[ReferenceSequence]) -> float | None:
    refs = refs[:MAX_INTRA_REFS]
    if len(refs) < 3:
        return None
    worst = 0.0
    for a, b in combinations(refs, 2):
        c = compare(a.sequence, b.sequence)
        if c.coverage >= 0.8:
            worst = max(worst, 1 - c.identity)
    return worst


def level(checks: list[dict]) -> tuple[str, str]:
    art = [c["label"] for c in checks if c["result"] == "artefact_possible"]
    if art:
        return "N0", "Artefact possible : " + " ; ".join(art) + ". À vérifier avant toute interprétation."
    possible = [c["label"] for c in checks if c["result"] == "possible"]
    if possible:
        return "N1", "Explication ordinaire encore possible : " + " ; ".join(possible) + "."
    untested = [c["label"] for c in checks if c["result"] == "non_testee"]
    return "N2", ("L'écart persiste après les tests disponibles. Restent à examiner : " + " ; ".join(untested) +
                  ". Le niveau N3 exige un second marqueur ou un second spécimen concordant ; seul un taxonomiste "
                  "peut aller au-delà. Ce n'est pas une nouvelle espèce.")


def evaluate_radar(db: Session, rec: RunRecorder, obs: Observation, result: dict,
                   refs_by_name: dict[str, list[ReferenceSequence]]) -> dict:
    reasons = []
    seq = obs.sequence or ""
    dna = [ln for c in result["candidates"] for ln in c["lines"]
           if ln["key"] == "adn" and ln.get("best_identity") is not None and ln.get("best_coverage", 0) >= 0.8]
    best_identity = max((ln["best_identity"] for ln in dna), default=None)
    blast_best = max((h["identity"] for h in result.get("blast_hits", []) if h.get("coverage", 0) >= 0.8), default=None)
    top = max(x for x in (best_identity, blast_best) if x is not None) if (best_identity or blast_best) else None
    aligned_any = [ln for c in result["candidates"] for ln in c["lines"]
                   if ln["key"] == "adn" and ln.get("best_identity") is not None]
    if seq and aligned_any and not dna and not blast_best:
        reasons.append("La séquence ne s'aligne sur aucune référence sur plus de 80 % de sa longueur "
                       "(autre fragment du gène, autre marqueur ou artefact).")
    if seq and top is not None and top < DIVERGENCE_FLAG:
        reasons.append(f"Séquence à {pc(top, 1)} d'identité au mieux avec les références comparées "
                       f"(signalement sous {pc(DIVERGENCE_FLAG, 0)}).")
    geo = [ln for c in result["candidates"] for ln in c["lines"] if ln["key"] == "repartition"
           and ln["result"] != "non_evalue"]
    if geo and all(ln["result"] == "contredit" for ln in geo):
        reasons.append("Observation hors de la répartition publiée de tous les candidats évalués.")
    if not reasons:
        return {"flagged": False}

    checks = []
    if seq:
        q = quality(seq)
        if q["length"] < 200 or (q["ambiguous_share"] or 0) > 0.01:
            checks.append(_check("qualite", "Qualité de la séquence", "artefact_possible", " ".join(q["issues"])))
        elif q["length"] < 500:
            checks.append(_check("qualite", "Qualité de la séquence", "possible", " ".join(q["issues"])))
        else:
            checks.append(_check("qualite", "Qualité de la séquence", "ecartee",
                                 f"{q['length']} pb, {q['ambiguous']} base(s) ambiguë(s)."))
        checks.append(translation_check(seq))
    n_refs = sum(len(v) for v in refs_by_name.values())
    checks.append(_check("references", "Base de référence incomplète",
                         "possible" if n_refs < MIN_REFS else "ecartee",
                         f"{n_refs} séquence(s) de référence comparée(s) pour {len(refs_by_name)} candidat(s)."))
    if seq and dna:
        best_c = max(result["candidates"], key=lambda c: next(
            (ln.get("best_identity") or 0) for ln in c["lines"] if ln["key"] == "adn"))
        refs = refs_by_name.get(best_c["name"], [])
        intra = _intra_divergence(refs)
        obs_div = 1 - (next(ln.get("best_identity") or 0 for ln in best_c["lines"] if ln["key"] == "adn"))
        if intra is None:
            checks.append(_check("intraspecifique", f"Variation à l'intérieur de {best_c['name']}", "non_testee",
                                 "Moins de 3 références pour estimer la variation interne de l'espèce."))
        else:
            checks.append(_check("intraspecifique", f"Variation à l'intérieur de {best_c['name']}",
                                 "possible" if obs_div <= intra else "ecartee",
                                 f"Divergence de l'observation {pc(obs_div, 1)} ; divergence maximale entre références "
                                 f"de l'espèce {pc(intra, 1)}."))
    checks += [
        _check("stade", "Stade de développement ou variation morphologique", "non_testee",
               "À examiner par un taxonomiste sur les médias et les mesures."),
        _check("references_erronees", "Références mal identifiées chez le fournisseur", "non_testee",
               "Non vérifiable automatiquement : examiner les spécimens de référence (BOLD, GenBank)."),
        _check("second_marqueur", "Confirmation par un second marqueur ou un second spécimen", "non_testee",
               "Une seule séquence disponible."),
    ]
    lvl, why = level(checks)
    cand = db.scalar(select(RadarCandidate).where(RadarCandidate.observation_id == obs.id))
    if cand is None:
        cand = RadarCandidate(observation_id=obs.id)
        db.add(cand)
    cand.reasons, cand.checks, cand.level, cand.level_reason, cand.run_id = reasons, checks, lvl, why, rec.run.id
    db.flush()
    rec.log(f"Unknown Life Radar : observation signalée ({lvl}).")
    return {"flagged": True, "candidate_id": str(cand.id), "number": cand.number, "level": lvl, "reasons": reasons}
