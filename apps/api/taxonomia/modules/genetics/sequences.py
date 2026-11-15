"""Séquences d'ADN : lecture FASTA, contrôle de qualité, comparaison par alignement.

Méthode de comparaison (documentée et reproductible) : alignement local de Smith-Waterman
(Biopython PairwiseAligner, score +2 / -3, ouverture de brèche -5, extension -2, valeurs proches
de celles de BLASTN). On rapporte :
  - l'identité = positions identiques / colonnes de l'alignement (brèches comprises) ;
  - la couverture = longueur de la requête couverte par l'alignement / longueur de la requête.
Une identité élevée sur une faible couverture ne prouve rien : les deux valeurs sont toujours affichées.
"""

import re
from dataclasses import dataclass

from Bio import Align

IUPAC = set("ACGTRYSWKMBDHVN")
AMBIGUOUS = set("RYSWKMBDHVN")


class SequenceError(ValueError):
    pass


def parse_fasta(text: str) -> list[tuple[str, str]]:
    """[(en-tête, séquence)] ; tolère une séquence brute sans en-tête."""
    records, header, chunks = [], None, []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            if header is not None or chunks:
                records.append((header or "", "".join(chunks)))
            header, chunks = line[1:].strip(), []
        else:
            chunks.append(line)
    if header is not None or chunks:
        records.append((header or "", "".join(chunks)))
    return [(h, clean(s, strict=False)) for h, s in records]


def clean(seq: str, strict: bool = True) -> str:
    s = re.sub(r"[\s\-\.]", "", seq.upper()).replace("U", "T")
    bad = set(s) - IUPAC
    if bad:
        if strict:
            raise SequenceError("Caractères non nucléotidiques : " + ", ".join(sorted(bad)[:10]))
        s = "".join(c for c in s if c in IUPAC)
    return s


def quality(seq: str) -> dict:
    """Indicateurs simples, affichés avec la séquence ; ils ne remplacent pas le chromatogramme."""
    n = len(seq)
    amb = sum(1 for c in seq if c in AMBIGUOUS)
    issues = []
    if n < 200:
        issues.append(f"Séquence courte ({n} pb) : comparaison peu fiable.")
    elif n < 500:
        issues.append(f"Séquence partielle ({n} pb) : le fragment COI de référence fait environ 650 pb.")
    if n and amb / n > 0.01:
        issues.append(f"{amb} base(s) ambiguë(s) ({amb / n:.1%}) : qualité de séquençage à vérifier.")
    return {"length": n, "ambiguous": amb, "ambiguous_share": round(amb / n, 4) if n else None, "issues": issues}


def _aligner() -> Align.PairwiseAligner:
    a = Align.PairwiseAligner()
    a.mode = "local"
    a.match_score, a.mismatch_score = 2, -3
    a.open_gap_score, a.extend_gap_score = -5, -2
    return a


_ALIGNER = _aligner()


@dataclass(frozen=True)
class Comparison:
    identity: float  # 0..1
    coverage: float  # 0..1 de la requête
    aligned_length: int


def compare(query: str, ref: str) -> Comparison:
    if not query or not ref:
        return Comparison(0.0, 0.0, 0)
    aln = _ALIGNER.align(query, ref)[0]
    counts = aln.counts()
    columns = counts.identities + counts.mismatches + counts.gaps
    if columns == 0:
        return Comparison(0.0, 0.0, 0)
    q_cov = sum(e - s for s, e in aln.aligned[0]) / len(query)
    return Comparison(counts.identities / columns, min(1.0, q_cov), columns)


def pc(x: float, digits: int = 1) -> str:
    """Pourcentage à la française : 98,5 %."""
    return f"{x * 100:.{digits}f}".replace(".", ",") + "\u202f%"
