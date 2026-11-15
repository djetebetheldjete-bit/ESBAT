"""Species Difference Engine : comparaison documentée de deux taxons du catalogue.

Chaque rubrique ne rapporte que ce qui est publié et importé ; une rubrique sans données est
signalée comme manquante, jamais complétée.

  - Classification (WoRMS) : rang commun le plus bas.
  - Milieu (WoRMS) : marin, saumâtre, eau douce, terrestre.
  - Répartition (OBIS, GBIF) : cellules de 5° occupées par chacun et en commun (indice de Jaccard),
    profondeurs et années publiées. L'effort d'échantillonnage inégal limite ces comparaisons.
  - Génétique (GenBank, BOLD, gène COI) : divergence maximale à l'intérieur de chaque espèce et
    divergence minimale entre les deux, sur alignements par paires. Si la divergence minimale entre
    espèces dépasse la divergence maximale à l'intérieur de chacune, il existe un « barcoding gap »
    (Meyer et Paulay 2005), argument en faveur de deux entités génétiquement distinctes ; sinon le COI
    ne les sépare pas.
  - Morphologie : aucune base de caractères n'est connectée ; rubrique signalée comme manquante.
"""

from itertools import combinations, product

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.modules.genetics.models import ReferenceSequence
from taxonomia.modules.genetics.sequences import compare, pc
from taxonomia.modules.runs.service import RunRecorder
from taxonomia.modules.taxonomy.models import Occurrence, Taxon

CELL = 5
MAX_REFS = 25
MIN_COVERAGE = 0.8


def _cells(db: Session, taxon: Taxon) -> set[tuple[float, float]]:
    gx = func.floor(func.ST_X(Occurrence.geom) / CELL) * CELL
    gy = func.floor(func.ST_Y(Occurrence.geom) / CELL) * CELL
    return {(float(x), float(y)) for x, y in db.execute(select(gx, gy).where(Occurrence.taxon_id == taxon.id)
                                                        .group_by(gx, gy)).all()}


def _occ_stats(db: Session, taxon: Taxon) -> dict:
    n, dmin, dmax, ymin, ymax = db.execute(select(
        func.count(Occurrence.id), func.min(func.coalesce(Occurrence.min_depth_m, Occurrence.max_depth_m)),
        func.max(func.coalesce(Occurrence.max_depth_m, Occurrence.min_depth_m)), func.min(Occurrence.year),
        func.max(Occurrence.year)).where(Occurrence.taxon_id == taxon.id)).one()
    return {"occurrences": n, "depth_min_m": dmin, "depth_max_m": dmax, "year_min": ymin, "year_max": ymax}


def _refs(db: Session, taxon: Taxon) -> list[ReferenceSequence]:
    return list(db.scalars(select(ReferenceSequence).where(
        (ReferenceSequence.taxon_id == taxon.id) | (ReferenceSequence.scientific_name == taxon.scientific_name))
        .order_by(ReferenceSequence.length.desc()).limit(MAX_REFS)))


def _divergences(pairs) -> list[float]:
    out = []
    for a, b in pairs:
        c = compare(a.sequence, b.sequence)
        if c.coverage >= MIN_COVERAGE:
            out.append(1 - c.identity)
    return out


def _genetics(db: Session, a: Taxon, b: Taxon) -> dict:
    ra, rb = _refs(db, a), _refs(db, b)
    if not ra or not rb:
        missing = [t.scientific_name for t, r in ((a, ra), (b, rb)) if not r]
        return {"available": False, "detail": "Aucune séquence COI importée pour : " + ", ".join(missing) +
                ". Importez les séquences de référence depuis la fiche de chaque taxon.",
                "references": {"a": len(ra), "b": len(rb)}}
    intra_a, intra_b = _divergences(combinations(ra, 2)), _divergences(combinations(rb, 2))
    inter = _divergences(product(ra, rb))
    if not inter:
        return {"available": False, "references": {"a": len(ra), "b": len(rb)},
                "detail": "Les séquences des deux taxons ne se recouvrent pas suffisamment (fragments différents ?)."}
    max_intra = max(intra_a + intra_b) if intra_a or intra_b else None
    min_inter = min(inter)
    gap = None if max_intra is None else min_inter - max_intra
    if gap is None:
        verdict = ("Divergence entre les deux taxons mesurée, mais pas leur variation interne (moins de deux "
                   "séquences par taxon) : l'existence d'un écart ne peut pas être évaluée.")
    elif gap > 0:
        verdict = (f"Écart génétique présent : la divergence minimale entre taxons ({pc(min_inter, 1)}) dépasse la "
                   f"divergence maximale à l'intérieur de chacun ({pc(max_intra, 1)}).")
    else:
        verdict = (f"Pas d'écart génétique : des séquences des deux taxons sont aussi proches ({pc(min_inter, 1)}) que "
                   f"des séquences d'un même taxon ({pc(max_intra, 1)}). Le COI ne les distingue pas.")
    return {"available": True, "references": {"a": len(ra), "b": len(rb)},
            "intra_max": {"a": max(intra_a) if intra_a else None, "b": max(intra_b) if intra_b else None},
            "inter_min": min_inter, "inter_max": max(inter), "inter_pairs": len(inter), "gap": gap, "verdict": verdict}


def _common_rank(a: Taxon, b: Taxon) -> dict:
    la = [(c["rank"], c["name"]) for c in a.classification or []]
    lb = {(c["rank"], c["name"]) for c in b.classification or []}
    shared = [x for x in la if x in lb]
    if not la or not lb:
        return {"available": False, "detail": "Classification WoRMS incomplète."}
    if not shared:
        return {"available": True, "shared": None, "detail": "Aucun rang commun dans la classification WoRMS."}
    rank, name = shared[-1]
    return {"available": True, "shared": {"rank": rank, "name": name},
            "detail": f"Rang commun le plus bas : {rank} {name}."}


def compare_taxa(db: Session, rec: RunRecorder, a: Taxon, b: Taxon) -> dict:
    ca, cb = _cells(db, a), _cells(db, b)
    union = ca | cb
    distribution = {"cell_degrees": CELL, "a": _occ_stats(db, a), "b": _occ_stats(db, b),
                    "cells": {"a": len(ca), "b": len(cb), "shared": len(ca & cb)},
                    "jaccard": round(len(ca & cb) / len(union), 3) if union else None,
                    "available": bool(ca and cb)}
    if not distribution["available"]:
        distribution["detail"] = "Occurrences manquantes pour au moins un des deux taxons."
    habitat = {k: {"a": getattr(a, f"is_{k}"), "b": getattr(b, f"is_{k}")}
               for k in ("marine", "brackish", "freshwater", "terrestrial")}
    genetics = _genetics(db, a, b)
    rec.log(f"Comparaison {a.scientific_name} / {b.scientific_name} : génétique "
            f"{'disponible' if genetics['available'] else 'indisponible'}.")
    return {
        "kind": "difference",
        "taxa": {"a": {"id": str(a.id), "name": a.scientific_name, "authority": a.authority, "status": a.status},
                 "b": {"id": str(b.id), "name": b.scientific_name, "authority": b.authority, "status": b.status}},
        "classification": _common_rank(a, b), "habitat": habitat, "distribution": distribution, "genetics": genetics,
        "morphology": {"available": False, "detail": "Aucune base de caractères morphologiques n'est connectée : "
                                                     "comparaison à faire à partir des descriptions publiées."},
        "method": __doc__.strip().split("\n\n")[1].replace("\n", " "),
        "references": ["Meyer C.P., Paulay G. (2005). DNA barcoding: error rates based on comprehensive sampling. "
                       "PLoS Biology 3(12): e422."],
        "limits": ["L'effort d'échantillonnage inégal limite les comparaisons de répartition.",
                   "Des séquences de référence mal identifiées chez le fournisseur faussent les divergences.",
                   "Le COI ne suffit pas à délimiter des espèces dans tous les groupes."],
    }


def run_comparison(db: Session, rec: RunRecorder) -> dict:
    a, b = db.get(Taxon, rec.run.params["taxon_a"]), db.get(Taxon, rec.run.params["taxon_b"])
    if a is None or b is None:
        raise ValueError("Taxon introuvable dans le catalogue")
    result = compare_taxa(db, rec, a, b)
    rec.set_outputs(results=result)
    return result
