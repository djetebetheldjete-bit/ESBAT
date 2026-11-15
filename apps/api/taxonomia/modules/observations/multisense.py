"""Multi-Sense : croiser les preuves disponibles pour proposer des espèces candidates.

Ce moteur ne « reconnaît » rien de lui-même. Pour chaque espèce candidate, il examine chaque ligne de
preuve disponible et dit si elle SOUTIENT, est COMPATIBLE avec, ou CONTREDIT le rattachement, ou si
elle n'a pas pu être évaluée. Il n'additionne pas des probabilités inventées : le niveau final se lit
dans ces lignes, et une identification n'est jamais déclarée certaine.

Lignes de preuve :
  - ADN (COI) : alignement de la séquence observée sur les séquences publiées du candidat (GenBank, BOLD).
    Seuils indicatifs : ≥ 98 % d'identité sur ≥ 80 % de la séquence soutient ; 95 à 98 % laisse l'espèce
    non tranchée ; < 95 % contredit. Ces seuils s'inspirent de la pratique des codes-barres (divergence
    de l'ordre de 2 % entre espèces, Ratnasingham et Hebert 2013) mais varient fortement selon les groupes.
  - Répartition : distance à l'occurrence publiée la plus proche (OBIS, GBIF) ; compatible sous 500 km,
    hors de la répartition connue au-delà de 2 000 km (ce qui peut aussi révéler un manque de données).
  - Profondeur : comparée à la plage des profondeurs publiées (marge de 20 %).
  - Morphologie et images : non évaluées automatiquement (aucune base de caractères ni modèle d'image
    validé n'est connecté) ; elles restent à examiner par un taxonomiste, avec les images de référence.
"""

from collections import defaultdict
from statistics import median

from geoalchemy2.shape import to_shape
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.modules.genetics import blast as blast_mod
from taxonomia.modules.genetics.models import ReferenceSequence
from taxonomia.modules.genetics.references import import_references
from taxonomia.modules.genetics.sequences import compare, pc, quality
from taxonomia.modules.observations.models import Observation, ObservationEvent, ObservationStatus
from taxonomia.modules.observations.radar import evaluate_radar
from taxonomia.modules.runs.service import RunRecorder
from taxonomia.modules.sources.http import SourceError
from taxonomia.modules.taxonomy.models import Occurrence, Taxon

SUPPORT, COMPATIBLE, UNRESOLVED, CONTRADICTS, NOT_EVALUATED = (
    "soutient", "compatible", "non_tranche", "contredit", "non_evalue")
DNA_SUPPORT, DNA_FLOOR, DNA_MIN_COVERAGE = 0.98, 0.95, 0.80
NEAR_KM, FAR_KM = 500, 2000
MAX_CANDIDATES = 15
MAX_REFS_PER_CANDIDATE = 60


def _species_name(name: str | None) -> str | None:
    """Binôme exploitable (« Genre espèce ») ; écarte « sp. », « cf. », « uncultured »…"""
    if not name:
        return None
    w = name.replace("UNVERIFIED:", "").split()
    if len(w) < 2 or not w[0][:1].isupper() or w[1] in ("sp.", "sp", "cf.", "aff.", "nr.") or w[0].lower() in (
            "uncultured", "unidentified"):
        return None
    return f"{w[0]} {w[1]}"


def _dna_line(obs_seq: str, refs: list[ReferenceSequence]) -> dict:
    if not obs_seq:
        return {"key": "adn", "result": NOT_EVALUATED, "detail": "Aucune séquence d'ADN dans l'observation."}
    if not refs:
        return {"key": "adn", "result": NOT_EVALUATED,
                "detail": "Aucune séquence COI publiée pour ce candidat dans GenBank ou BOLD."}
    scored = sorted(((compare(obs_seq, r.sequence), r) for r in refs[:MAX_REFS_PER_CANDIDATE]),
                    key=lambda t: (t[0].coverage >= DNA_MIN_COVERAGE, t[0].identity), reverse=True)
    best, ref = scored[0]
    identities = [c.identity for c, _ in scored if c.coverage >= DNA_MIN_COVERAGE]
    if best.coverage < DNA_MIN_COVERAGE:
        result = NOT_EVALUATED
        detail = (f"Recouvrement insuffisant avec les {len(refs)} référence(s) "
                  f"({pc(best.coverage, 0)} de la séquence) : fragments différents du gène ?")
    else:
        result = SUPPORT if best.identity >= DNA_SUPPORT else UNRESOLVED if best.identity >= DNA_FLOOR else CONTRADICTS
        detail = (f"Identité maximale {pc(best.identity, 1)} sur {pc(best.coverage, 0)} de la séquence "
                  f"({ref.source_key.upper()} {ref.accession}) ; médiane {pc(median(identities), 1)} "
                  f"sur {len(identities)} référence(s).")
    return {"key": "adn", "result": result, "detail": detail, "best_identity": round(best.identity, 4),
            "best_coverage": round(best.coverage, 4), "best_accession": ref.accession, "best_source": ref.source_key,
            "best_url": ref.url, "references": len(refs)}


def _geo_line(db: Session, obs: Observation, taxon: Taxon | None) -> dict:
    if obs.geom is None:
        return {"key": "repartition", "result": NOT_EVALUATED, "detail": "Position de l'observation non renseignée."}
    if taxon is None:
        return {"key": "repartition", "result": NOT_EVALUATED,
                "detail": "Candidat absent du catalogue : importez sa fiche et ses occurrences pour comparer."}
    n = db.scalar(select(func.count(Occurrence.id)).where(Occurrence.taxon_id == taxon.id)) or 0
    if n == 0:
        return {"key": "repartition", "result": NOT_EVALUATED,
                "detail": "Aucune occurrence importée pour ce candidat."}
    x, y = observation_point(obs)
    point = func.ST_GeogFromText(f"SRID=4326;POINT({x} {y})")
    dist = func.ST_Distance(func.Geography(Occurrence.geom), point)
    nearest_m = db.scalar(select(func.min(dist)).where(Occurrence.taxon_id == taxon.id))
    near = db.scalar(select(func.count(Occurrence.id)).where(
        Occurrence.taxon_id == taxon.id, func.ST_DWithin(func.Geography(Occurrence.geom), point, NEAR_KM * 1000))) or 0
    km = (nearest_m or 0) / 1000
    if km <= NEAR_KM:
        result, why = COMPATIBLE, f"{near} occurrence(s) publiée(s) à moins de {NEAR_KM} km"
    elif km >= FAR_KM:
        result, why = CONTRADICTS, "hors de la répartition publiée (ou zone peu échantillonnée)"
    else:
        result, why = UNRESOLVED, "en marge de la répartition publiée"
    return {"key": "repartition", "result": result, "nearest_km": round(km, 1), "within_near": near, "occurrences": n,
            "detail": f"Occurrence la plus proche à {km:,.0f} km ; {why} (sur {n} occurrence(s) importée(s))."
            .replace(",", " ")}


def _depth_line(db: Session, obs: Observation, taxon: Taxon | None) -> dict:
    if obs.depth_m is None:
        return {"key": "profondeur", "result": NOT_EVALUATED, "detail": "Profondeur de l'observation non renseignée."}
    if taxon is None:
        return {"key": "profondeur", "result": NOT_EVALUATED, "detail": "Candidat absent du catalogue."}
    lo, hi, n = db.execute(select(func.min(func.coalesce(Occurrence.min_depth_m, Occurrence.max_depth_m)),
                                  func.max(func.coalesce(Occurrence.max_depth_m, Occurrence.min_depth_m)),
                                  func.count(Occurrence.id)).where(
        Occurrence.taxon_id == taxon.id,
        func.coalesce(Occurrence.min_depth_m, Occurrence.max_depth_m).is_not(None))).one()
    if not n:
        return {"key": "profondeur", "result": NOT_EVALUATED,
                "detail": "Aucune profondeur publiée dans les occurrences importées."}
    margin = max(5.0, 0.2 * hi)
    ok = lo - margin <= obs.depth_m <= hi + margin
    return {"key": "profondeur", "result": COMPATIBLE if ok else CONTRADICTS, "range_m": [lo, hi], "with_depth": n,
            "detail": f"Profondeurs publiées de {lo:g} à {hi:g} m ({n} occurrence(s)) ; "
                      f"observation à {obs.depth_m:g} m."}


def _level(lines: list[dict]) -> tuple[str, str]:
    res = {ln["key"]: ln["result"] for ln in lines}
    contra = [k for k, v in res.items() if v == CONTRADICTS]
    if res.get("adn") == CONTRADICTS:
        return "contredite", "La séquence d'ADN s'écarte des références publiées de ce candidat."
    if res.get("adn") == SUPPORT and not contra:
        return "etayee", ("Séquence d'ADN très proche des références et aucune preuve contraire. "
                          "Identification étayée, à confirmer par un taxonomiste.")
    if res.get("adn") == SUPPORT:
        return "a_examiner", "ADN proche des références mais " + ", ".join(contra) + " en désaccord : à examiner."
    if contra:
        return "incertaine", "Preuve contraire : " + ", ".join(contra) + "."
    if COMPATIBLE in res.values() or res.get("adn") == UNRESOLVED:
        return "compatible", "Compatible avec les données disponibles, sans preuve décisive."
    return "insuffisante", "Données insuffisantes pour évaluer ce candidat."


LEVEL_ORDER = {"etayee": 0, "a_examiner": 1, "compatible": 2, "incertaine": 3, "insuffisante": 4, "contredite": 5}


def analyze(db: Session, rec: RunRecorder, obs: Observation, use_blast: bool) -> dict:
    seq = obs.sequence or ""
    q = quality(seq) if seq else None
    proposed = db.get(Taxon, obs.proposed_taxon_id) if obs.proposed_taxon_id else None
    names: list[str] = []
    origin: dict[str, str] = {}
    blast_hits: list[dict] = []
    source_errors: list[str] = []

    if proposed:
        names.append(proposed.scientific_name)
        origin[proposed.scientific_name] = "nom proposé par l'observateur"
    if seq and use_blast:
        try:
            blast_hits = blast_mod.run_blast(db, rec, seq)
        except SourceError as exc:
            source_errors.append(f"BLAST : {exc}")
            rec.log(f"BLAST indisponible : {exc}")
        for h in blast_hits:
            n = _species_name(h["title"])
            if n and n not in names:
                names.append(n)
                origin[n] = "correspondance BLAST (GenBank)"
    if proposed and proposed.genus and seq:
        try:
            import_references(db, rec, proposed.genus, ["ncbi", "bold"])
        except SourceError as exc:
            source_errors.append(str(exc))
        genus_refs = db.scalars(select(ReferenceSequence.scientific_name).where(
            ReferenceSequence.scientific_name.like(f"{proposed.genus} %")).distinct()).all()
        for n in sorted({_species_name(x) for x in genus_refs} - {None}):
            if n not in names:
                names.append(n)
                origin[n] = f"espèce du genre {proposed.genus} présente dans GenBank ou BOLD"
    for n in list(names)[:MAX_CANDIDATES]:
        if origin.get(n, "").startswith("correspondance BLAST"):
            have = db.scalar(select(func.count(ReferenceSequence.id)).where(ReferenceSequence.scientific_name == n))
            if not have:
                try:
                    import_references(db, rec, n, ["bold"])
                except SourceError as exc:
                    source_errors.append(str(exc))

    refs_by_name: dict[str, list[ReferenceSequence]] = defaultdict(list)
    if names:
        wanted = names[:MAX_CANDIDATES]
        for r in db.scalars(select(ReferenceSequence).where(ReferenceSequence.scientific_name.in_(wanted))):
            refs_by_name[r.scientific_name].append(r)

    candidates = []
    for n in names[:MAX_CANDIDATES]:
        taxon = db.scalar(select(Taxon).where(Taxon.scientific_name == n))
        lines = [_dna_line(seq, refs_by_name.get(n, [])), _geo_line(db, obs, taxon), _depth_line(db, obs, taxon),
                 {"key": "morphologie", "result": NOT_EVALUATED,
                  "detail": f"{len(obs.morphology or [])} mesure(s) saisie(s) ; aucune base de caractères connectée : "
                            "comparaison par un taxonomiste."},
                 {"key": "images", "result": NOT_EVALUATED,
                  "detail": f"{len(obs.file_ids or [])} fichier(s) joint(s) ; aucun modèle d'image validé : "
                            "comparaison visuelle avec les images de référence FathomNet."}]
        level, why = _level(lines)
        candidates.append({"name": n, "taxon_id": str(taxon.id) if taxon else None, "origin": origin.get(n),
                           "level": level, "level_reason": why, "lines": lines})
    candidates.sort(key=lambda c: (LEVEL_ORDER[c["level"]],
                                   -(next((ln.get("best_identity") or 0) for ln in c["lines"] if ln["key"] == "adn"))))

    supported = [c for c in candidates if c["level"] == "etayee"]
    missing = []
    if not seq:
        missing.append("Séquence d'ADN (COI) : la preuve la plus discriminante pour la plupart des groupes.")
    if obs.geom is None:
        missing.append("Position de l'observation.")
    if obs.depth_m is None:
        missing.append("Profondeur.")
    if not obs.file_ids:
        missing.append("Photographies ou vidéos originales.")
    if not obs.morphology:
        missing.append("Mesures morphologiques.")
    if not names:
        missing.append("Aucun candidat : proposez un nom (genre au moins) ou lancez une comparaison BLAST "
                       "de la séquence.")
    missing.append("Analyse automatique des images : aucun modèle validé n'est encore connecté.")

    if len(supported) > 1:
        verdict = ("Plusieurs espèces sont aussi proches de la séquence : le gène COI ne suffit pas à trancher. "
                   "Un autre marqueur ou l'examen morphologique est nécessaire.")
    elif supported:
        verdict = (f"Candidat le mieux étayé : {supported[0]['name']}. Ce n'est pas une identification validée : "
                   "elle doit être confirmée par un taxonomiste.")
    elif candidates:
        verdict = "Aucun candidat n'est étayé par l'ADN : l'identification reste ouverte."
    else:
        verdict = "Données insuffisantes pour proposer un candidat."

    result = {"kind": "multisense", "observation_id": str(obs.id), "verdict": verdict, "candidates": candidates,
              "sequence_quality": q, "blast_hits": blast_hits[:10], "missing_data": missing,
              "source_errors": source_errors,
              "method": __doc__.split("Lignes de preuve :")[0].strip().replace("\n", " "),
              "thresholds": {"dna_support": DNA_SUPPORT, "dna_floor": DNA_FLOOR, "dna_min_coverage": DNA_MIN_COVERAGE,
                             "near_km": NEAR_KM, "far_km": FAR_KM},
              "references": ["Ratnasingham S., Hebert P.D.N. (2013). A DNA-based registry for all animal species: the "
                             "Barcode Index Number (BIN) system. PLoS ONE 8(7): e66213."]}
    radar = evaluate_radar(db, rec, obs, result, refs_by_name)
    result["radar"] = radar
    return result


def run_analysis(db: Session, rec: RunRecorder) -> dict:
    """Point d'entrée des exécutions « multisense.analysis »."""
    obs = db.get(Observation, rec.run.params["observation_id"])
    if obs is None:
        raise SourceError("Observation introuvable.")
    result = analyze(db, rec, obs, bool(rec.run.params.get("blast")))
    obs.last_analysis_run_id = rec.run.id
    if obs.status == ObservationStatus.SOUMISE.value:
        obs.status = ObservationStatus.ANALYSEE.value
    if result["radar"] and result["radar"].get("flagged") and obs.status != ObservationStatus.IDENTIFIEE.value:
        obs.status = ObservationStatus.A_VERIFIER.value
    db.add(ObservationEvent(observation_id=obs.id, action="analyse", actor_id=rec.run.started_by,
                            details={"run_id": str(rec.run.id), "verdict": result["verdict"]}))
    rec.set_outputs(results=result)
    return result


def observation_point(obs: Observation) -> tuple[float, float] | None:
    if obs.geom is None:
        return None
    p = to_shape(obs.geom)
    return p.x, p.y
