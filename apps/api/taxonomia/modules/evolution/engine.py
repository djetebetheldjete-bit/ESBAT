"""Evolutionary Intelligence : arbre de distances à partir de séquences COI publiées ou observées.

Méthode (reproductible, chaque choix est rapporté avec le résultat) :
  1. Pour chaque paire de séquences : alignement local (même paramétrage que Multi-Sense), puis distance
     de Kimura à deux paramètres (K2P, Kimura 1980) sur les colonnes alignées sans brèche ni base ambiguë.
     Une paire qui se recouvre sur moins de 300 positions n'est pas comparée.
  2. Arbre de Neighbor-Joining (Saitou et Nei 1987, Biopython), enraciné au point médian pour l'affichage.
  3. Monophylie : les séquences d'une même espèce forment-elles un groupe à part dans l'arbre ?
  4. Concordance avec la classification WoRMS : l'espèce génétiquement la plus proche de chaque espèce
     appartient-elle au même genre ?

Limites : les alignements par paires ne remplacent pas un alignement multiple ; sans rééchantillonnage
(bootstrap), la robustesse des branches n'est pas évaluée ; l'enracinement au point médian suppose un
taux d'évolution homogène ; un seul marqueur (COI) ne retrace pas toute l'histoire évolutive.
"""

import io
import math
from itertools import combinations

from Bio import Align, Phylo
from Bio.Phylo.TreeConstruction import DistanceMatrix, DistanceTreeConstructor
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from taxonomia.modules.genetics.models import ReferenceSequence
from taxonomia.modules.genetics.sequences import pc
from taxonomia.modules.observations.models import Observation
from taxonomia.modules.runs.service import RunRecorder
from taxonomia.modules.taxonomy.models import Taxon

METHOD = ("Distances de Kimura à deux paramètres (K2P) sur alignements locaux par paires, colonnes sans brèche ni "
          "base ambiguë, 300 positions communes au moins ; arbre de Neighbor-Joining enraciné au point médian ; "
          "monophylie des espèces ; espèce la plus proche comparée au genre WoRMS.")
LIMITS = [
    "Des alignements par paires ne remplacent pas un alignement multiple.",
    "Sans rééchantillonnage (bootstrap), la robustesse des branches n'est pas évaluée.",
    "L'enracinement au point médian suppose un taux d'évolution homogène.",
    "Un seul marqueur (COI) ne retrace pas toute l'histoire évolutive.",
    "Des séquences de référence mal identifiées chez le fournisseur faussent l'arbre.",
]
MIN_OVERLAP = 300
MAX_PER_TAXON = 10
MAX_LEAVES = 80
PURINES, PYRIMIDINES = set("AG"), set("CT")


class TreeError(ValueError):
    pass


def _aligner() -> Align.PairwiseAligner:
    a = Align.PairwiseAligner()
    a.mode = "local"
    a.match_score, a.mismatch_score = 2, -3
    a.open_gap_score, a.extend_gap_score = -5, -2
    return a


_ALIGNER = _aligner()


def k2p(s1: str, s2: str) -> tuple[float | None, int]:
    """Distance K2P et nombre de positions comparées (None si recouvrement insuffisant ou saturation)."""
    aln = _ALIGNER.align(s1, s2)[0]
    a, b = aln[0], aln[1]
    n = ts = tv = 0
    for x, y in zip(a, b, strict=True):
        if x not in "ACGT" or y not in "ACGT":
            continue
        n += 1
        if x != y:
            if {x, y} <= PURINES or {x, y} <= PYRIMIDINES:
                ts += 1
            else:
                tv += 1
    if n < MIN_OVERLAP:
        return None, n
    p, q = ts / n, tv / n
    w1, w2 = 1 - 2 * p - q, 1 - 2 * q
    if w1 <= 0 or w2 <= 0:
        return None, n  # saturation : distance non estimable
    return -0.5 * math.log(w1) - 0.25 * math.log(w2), n


def _clade_json(clade, meta: dict) -> dict:
    node = {"length": round(clade.branch_length or 0.0, 6)}
    if clade.is_terminal():
        node["leaf"] = meta[clade.name]
    else:
        node["children"] = [_clade_json(c, meta) for c in clade.clades]
    return node


def build_tree(db: Session, rec: RunRecorder, taxon_ids: list[str], observation_ids: list[str],
               max_per_taxon: int = MAX_PER_TAXON) -> dict:
    leaves: list[dict] = []
    seqs: dict[str, str] = {}
    notes: list[str] = []
    for tid in taxon_ids:
        t = db.get(Taxon, tid)
        if t is None:
            raise TreeError("Taxon introuvable dans le catalogue")
        refs = db.scalars(select(ReferenceSequence).where(or_(ReferenceSequence.taxon_id == t.id,
                                                              ReferenceSequence.scientific_name == t.scientific_name))
                          .order_by(ReferenceSequence.length.desc()).limit(max_per_taxon)).all()
        if not refs:
            notes.append(f"{t.scientific_name} : aucune séquence de référence importée, absent de l'arbre.")
            continue
        for r in refs:
            key = f"L{len(leaves)}"
            leaves.append({"key": key, "label": f"{r.scientific_name} {r.accession}", "species": r.scientific_name,
                           "genus": t.genus, "kind": "reference", "source": r.source_key, "accession": r.accession,
                           "url": r.url, "taxon_id": str(t.id)})
            seqs[key] = r.sequence
            rec.add_input(r.url or r.accession, nature="observation",
                          extra={"source": r.source_key, "accession": r.accession, "length": r.length})
    for oid in observation_ids:
        o = db.get(Observation, oid)
        if o is None:
            raise TreeError("Observation introuvable")
        if not o.sequence:
            notes.append(f"OBS-{o.number:04d} : pas de séquence, absente de l'arbre.")
            continue
        key = f"L{len(leaves)}"
        leaves.append({"key": key, "label": f"OBS-{o.number:04d}", "species": None, "genus": None,
                       "kind": "observation", "observation_id": str(o.id), "title": o.title})
        seqs[key] = o.sequence
        rec.add_input(f"observation:{o.id}", nature="observation", extra={"length": len(o.sequence)})
    if len(leaves) > MAX_LEAVES:
        raise TreeError(f"{len(leaves)} séquences : au plus {MAX_LEAVES} par arbre (réduisez le nombre par taxon).")
    if len(leaves) < 3:
        raise TreeError("Il faut au moins 3 séquences pour construire un arbre. " + " ".join(notes))

    keys = [lf["key"] for lf in leaves]
    dist: dict[tuple[str, str], float] = {}
    missing: dict[str, int] = {k: 0 for k in keys}
    for a, b in combinations(keys, 2):
        d, _ = k2p(seqs[a], seqs[b])
        if d is None:
            missing[a] += 1
            missing[b] += 1
        else:
            dist[(a, b)] = dist[(b, a)] = d
    # Retire les séquences qui ne se comparent pas aux autres (fragments différents, saturation)
    dropped = [k for k in keys if missing[k] > 0]
    while dropped:
        worst = max(dropped, key=lambda k: missing[k])
        keys.remove(worst)
        lab = next(lf["label"] for lf in leaves if lf["key"] == worst)
        notes.append(f"{lab} retirée : recouvrement insuffisant (moins de {MIN_OVERLAP} positions) ou distance "
                     "saturée avec d'autres séquences.")
        missing = {k: sum(1 for o in keys if o != k and (k, o) not in dist) for k in keys}
        dropped = [k for k in keys if missing[k] > 0]
    if len(keys) < 3:
        raise TreeError("Moins de 3 séquences comparables entre elles. " + " ".join(notes))

    matrix = [[dist[(keys[i], keys[j])] for j in range(i)] + [0.0] for i in range(len(keys))]
    tree = DistanceTreeConstructor().nj(DistanceMatrix(keys, matrix))
    tree.root_at_midpoint()
    meta = {lf["key"]: lf for lf in leaves if lf["key"] in keys}
    newick = io.StringIO()
    Phylo.write(tree, newick, "newick")

    # Monophylie de chaque espèce représentée par au moins 2 séquences
    by_species: dict[str, list[str]] = {}
    for k in keys:
        sp = meta[k]["species"]
        if sp:
            by_species.setdefault(sp, []).append(k)
    monophyly = []
    for sp, ks in sorted(by_species.items()):
        if len(ks) < 2:
            continue
        ca = tree.common_ancestor(ks)
        inside = {c.name for c in ca.get_terminals()}
        # Seules les références d'autres espèces rompent la monophylie ; une observation (non identifiée)
        # placée dans le groupe est signalée à part.
        intruders = sorted(meta[k]["label"] for k in inside - set(ks) if meta[k]["species"])
        placed = sorted(meta[k]["label"] for k in inside - set(ks) if meta[k]["kind"] == "observation")
        intra = [dist[(a, b)] for a, b in combinations(ks, 2)]
        monophyly.append({"species": sp, "sequences": len(ks), "monophyletic": not intruders,
                          "intruders": intruders, "observations_inside": placed, "max_intra_k2p": max(intra)})

    # Concordance avec la classification : espèce génétiquement la plus proche de chaque espèce
    concordance = []
    species = sorted(by_species)
    for sp in species:
        others = [o for o in species if o != sp]
        if not others:
            continue
        mean = {o: sum(dist[(a, b)] for a in by_species[sp] for b in by_species[o]) /
                (len(by_species[sp]) * len(by_species[o])) for o in others}
        nearest = min(mean, key=mean.get)
        g1, g2 = sp.split()[0], nearest.split()[0]
        has_congener = any(o.split()[0] == g1 for o in others)
        concordance.append({"species": sp, "nearest": nearest, "mean_k2p": mean[nearest],
                            "same_genus": g1 == g2, "congeners_in_tree": has_congener,
                            "incongruent": has_congener and g1 != g2})

    obs_place = []
    for k in keys:
        if meta[k]["kind"] != "observation":
            continue
        near = sorted(((dist[(k, o)], o) for o in keys if o != k and meta[o]["kind"] == "reference"))[:3]
        obs_place.append({"label": meta[k]["label"], "nearest": [{"label": meta[o]["label"], "k2p": d}
                                                                for d, o in near]})

    findings = []
    for m in monophyly:
        if not m["monophyletic"]:
            findings.append(f"Les séquences de {m['species']} ne forment pas un groupe à part (s'y mêlent : "
                            f"{', '.join(m['intruders'][:5])}) : erreur d'identification des références, espèces "
                            "cryptiques ou limite du marqueur, à examiner.")
    for c in concordance:
        if c["incongruent"]:
            findings.append(f"{c['species']} est génétiquement plus proche de {c['nearest']} (K2P moyenne "
                            f"{pc(c['mean_k2p'])}) que de ses congénères : classification et COI ne concordent pas.")
    if not findings:
        findings.append("Aucune incohérence détectée entre l'arbre et la classification pour les séquences comparées.")
    rec.log(f"Arbre NJ sur {len(keys)} séquence(s), {len(notes)} remarque(s).")
    return {"kind": "tree", "tree": _clade_json(tree.root, meta), "newick": newick.getvalue().strip(),
            "leaves": len(keys), "monophyly": monophyly, "concordance": concordance, "observations": obs_place,
            "findings": findings, "notes": notes,
            "method": METHOD, "limits": LIMITS,
            "references": ["Kimura M. (1980). A simple method for estimating evolutionary rates of base "
                           "substitutions through comparative studies of nucleotide sequences. J. Mol. Evol. 16: "
                           "111-120.",
                           "Saitou N., Nei M. (1987). The neighbor-joining method: a new method for reconstructing "
                           "phylogenetic trees. Mol. Biol. Evol. 4(4): 406-425."]}


def run_tree(db: Session, rec: RunRecorder) -> dict:
    p = rec.run.params
    res = build_tree(db, rec, p.get("taxon_ids", []), p.get("observation_ids", []),
                     int(p.get("max_per_taxon") or MAX_PER_TAXON))
    rec.set_outputs(results=res)
    return res
