/** Vocabulaire commun de Multi-Sense, du radar et des comparaisons : mêmes mots et mêmes couleurs partout. */

export const LINE_LABEL: Record<string, string> = {
  adn: "ADN (COI)",
  repartition: "Répartition",
  profondeur: "Profondeur",
  morphologie: "Morphologie",
  images: "Images",
};

const RESULT: Record<string, { label: string; cls: string }> = {
  soutient: { label: "Soutient", cls: "border-lagoon/60 text-lagoon" },
  compatible: { label: "Compatible", cls: "border-lagoon/40 text-foam" },
  non_tranche: { label: "Non tranché", cls: "border-n-prevision/60 text-n-prevision" },
  contredit: { label: "Contredit", cls: "border-alert/60 text-alert" },
  non_evalue: { label: "Non évalué", cls: "border-shelf text-kelp" },
  // explications du radar
  ecartee: { label: "Écartée", cls: "border-lagoon/50 text-lagoon" },
  possible: { label: "Possible", cls: "border-n-prevision/60 text-n-prevision" },
  artefact_possible: { label: "Artefact possible", cls: "border-alert/60 text-alert" },
  non_testee: { label: "Non testée", cls: "border-shelf text-kelp" },
};

export function ResultBadge({ result }: { result: string }) {
  const r = RESULT[result] ?? { label: result, cls: "border-shelf text-kelp" };
  return <span className={`inline-flex whitespace-nowrap rounded-full border px-2 py-0.5 text-xs ${r.cls}`}>{r.label}</span>;
}

export const CANDIDATE_LEVEL: Record<string, { label: string; cls: string }> = {
  etayee: { label: "Étayée, à confirmer", cls: "text-lagoon" },
  a_examiner: { label: "À examiner", cls: "text-n-prevision" },
  compatible: { label: "Compatible", cls: "text-foam" },
  incertaine: { label: "Incertaine", cls: "text-n-prevision" },
  insuffisante: { label: "Données insuffisantes", cls: "text-kelp" },
  contredite: { label: "Contredite", cls: "text-alert" },
};

export function RadarLadder({ level }: { level: string }) {
  return (
    <div className="flex gap-1" role="img" aria-label={`Niveau ${level} sur l’échelle N0 à N4`}>
      {["N0", "N1", "N2", "N3", "N4"].map((n) => (
        <span key={n} className={`rounded px-2 py-0.5 text-xs font-semibold ${n === level ? "bg-ocean text-abyss" : "border border-shelf text-kelp"}`}>
          {n}
        </span>
      ))}
    </div>
  );
}

export const pct = (x: number | null | undefined, d = 1) =>
  x == null ? "—" : `${(x * 100).toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d })} %`;
