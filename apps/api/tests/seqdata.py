"""Séquences FICTIVES pour les tests (générées, pas des séquences publiées).

Une séquence de base de 600 pb sans codon stop (codes mitochondriaux 2 et 5) dans le cadre 1,
puis des variantes à divergence contrôlée (remplacement de codons entiers par d'autres codons non stop).
"""

import random

_STOPS = {"TAA", "TAG", "AGA", "AGG"}
_CODONS = [a + b + c for a in "ACGT" for b in "ACGT" for c in "ACGT" if a + b + c not in _STOPS]


def base(seed: int = 1, n_codons: int = 200) -> str:
    r = random.Random(seed)
    return "".join(r.choice(_CODONS) for _ in range(n_codons))


def mutate(seq: str, share: float, seed: int) -> str:
    """Remplace une part des codons (part de codons, pas de nucléotides)."""
    r = random.Random(seed)
    codons = [seq[i:i + 3] for i in range(0, len(seq), 3)]
    for i in r.sample(range(len(codons)), int(len(codons) * share)):
        codons[i] = r.choice([c for c in _CODONS if c != codons[i]])
    return "".join(codons)


BASE = base()
EXEMPLARIS = [mutate(BASE, 0.01 * k, 100 + k) for k in range(5)]  # quelques codons différents au plus
ALTER_BASE = mutate(BASE, 0.25, 7)
ALTER = [mutate(ALTER_BASE, 0.01 * k, 200 + k) for k in range(5)]
OBS_CLOSE = mutate(EXEMPLARIS[0], 0.01, 300)  # proche d'exemplaris
OBS_FAR = mutate(BASE, 0.2, 400)  # loin des deux espèces
# Séquence divergente parsemée de codons stop dans tous les cadres (pseudogène simulé)
STOPPY = "".join(OBS_FAR[i:i + 50] + "TTAGTAAGTAAT" for i in range(0, len(OBS_FAR), 50))
