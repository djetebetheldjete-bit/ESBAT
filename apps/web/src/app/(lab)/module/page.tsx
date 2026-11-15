"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ErrorNote, Loading, PageTitle, Planned } from "@/components/ui";
import { type ModuleInfo, useApi } from "@/lib/hooks";

// Ce que chaque module exigera avant d'être ouvert : ce sont les contrôles de passage du plan de développement.
const REQUIREMENTS: Record<string, string[]> = {
  "multi-sense": [
    "Connexions GBIF, NCBI, BOLD et FathomNet testées contre les services réels.",
    "Modèle d’images choisi et évalué sur des jeux d’images annotés publiés, avec ses erreurs mesurées.",
    "Résultats comparés à des identifications publiées avant toute mise à disposition.",
  ],
  "unknown-radar": [
    "Catalogue de référence et occurrences importés pour les groupes étudiés.",
    "Explications ordinaires testées en premier : erreur d’identification, variation individuelle, stade de développement, données insuffisantes.",
    "Aucun candidat présenté comme une nouvelle espèce : seulement comme une observation à vérifier.",
  ],
  "species-difference": [
    "Caractères morphologiques et génétiques documentés pour les espèces comparées, avec leurs sources.",
    "Comparaisons limitées à ce qui est publié : un caractère non documenté est affiché comme manquant.",
  ],
  evolutionary: [
    "Séquences récupérées depuis NCBI ou BOLD avec leurs numéros d’accession.",
    "Alignement et arbres par des méthodes publiées (par exemple MAFFT, IQ-TREE), avec leurs limites affichées.",
  ],
  hypotheses: [
    "Dossiers d’observations complets (Evidence Vault).",
    "Chaque hypothèse avec les preuves pour et contre, les données manquantes et un protocole de vérification ; validation par un chercheur autre que l’auteur.",
  ],
  lab: ["Projets, analyses rejouables et rapports relus par un pair, sur le modèle déjà éprouvé."],
  deep: [
    "Choix du constructeur du prototype et des formats de télémétrie.",
    "Passerelle qui reçoit vidéo, capteurs et échantillons ; aucune commande robotique sans autorisation humaine ni sécurités embarquées indépendantes.",
    "Sous l’eau, ni GPS ni radio : positionnement acoustique et liaison par câble pour un ROV, modem acoustique pour un AUV.",
  ],
};

function ModuleView() {
  const key = useSearchParams().get("m") ?? "";
  const { data, error, loading, reload } = useApi<ModuleInfo[]>("/platform/modules");
  if (loading) return <Loading />;
  if (error) return <ErrorNote message={error.message} onRetry={reload} />;
  const mod = data?.find((m) => m.key === key);
  if (!mod) return <ErrorNote message="Module inconnu." />;
  const req = REQUIREMENTS[key] ?? [];
  return (
    <>
      <PageTitle title={mod.name} intro={mod.summary}>
        <p className="mt-3"><Planned phase={mod.phase} /></p>
      </PageTitle>
      <section className="max-w-3xl">
        <p className="text-sm text-kelp">
          Ce module n’est pas encore construit. Il n’affiche donc aucune donnée : pas d’exemple, pas de démonstration présentée comme un résultat.
        </p>
        {req.length > 0 && (
          <>
            <h2 className="font-display mt-8 text-xl">Avant de l’ouvrir</h2>
            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm">{req.map((r) => <li key={r}>{r}</li>)}</ul>
          </>
        )}
        <p className="mt-8 text-sm">
          Disponible aujourd’hui : le <Link href="/catalogue" className="text-lagoon underline underline-offset-2">catalogue</Link> (WoRMS et OBIS) et l’
          <Link href="/explorer" className="text-lagoon underline underline-offset-2">Ocean Explorer</Link>.
        </p>
      </section>
    </>
  );
}

export default function ModulePage() {
  return <Suspense fallback={<Loading />}><ModuleView /></Suspense>;
}
