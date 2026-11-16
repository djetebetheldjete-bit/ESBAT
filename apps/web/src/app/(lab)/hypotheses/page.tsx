"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import LoginRequired from "@/components/LoginRequired";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import type { ObsSummary } from "@/lib/types";

const RULES = [
  "Pour chaque espèce candidate non contredite par l’analyse Multi-Sense (trois au plus) : « l’organisme appartient à cette espèce ».",
  "Si l’observation est signalée par l’Unknown Life Radar : « artefact de séquence » tant qu’un test d’artefact n’est pas écarté ; « espèce décrite mais absente des bases de séquences », l’explication la plus fréquente ; « population divergente d’une espèce connue » si la variation interne n’est pas écartée.",
  "« Lignée non décrite » seulement au niveau N2 du radar, présentée comme une hypothèse à vérifier : spécimens de référence, plusieurs marqueurs et description formelle sont nécessaires.",
  "Sans analyse enregistrée ou sans élément applicable, le générateur ne propose rien et dit pourquoi.",
];

function Generator() {
  const { user } = useAuth();
  const router = useRouter();
  const obs = useApi<{ items: ObsSummary[] }>(user?.role !== "visiteur" ? "/observations" : null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (user?.role === "visiteur") return <p className="text-sm text-kelp">Réservé aux membres (chercheurs, taxonomistes, étudiants).</p>;

  async function start(o: ObsSummary) {
    setBusy(o.id);
    setErr(null);
    try {
      const d = await api<{ id: string }>("/vault/dossiers", { method: "POST", body: JSON.stringify({ title: `${o.ref} · ${o.title}`, observation_ids: [o.id] }) });
      await api(`/vault/dossiers/${d.id}/hypotheses/generate`, { method: "POST", body: JSON.stringify({ observation_id: o.id }) });
      router.push(`/vault/dossier?id=${d.id}`);
    } catch (e) {
      setErr((e as ApiError).message);
      setBusy(null);
    }
  }

  const analysed = (obs.data?.items ?? []).filter((o) => o.status !== "soumise");
  return (
    <>
      <section className="max-w-3xl">
        <h2 className="font-display text-xl">Règles appliquées</h2>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">{RULES.map((r) => <li key={r}>{r}</li>)}</ul>
        <p className="mt-2 text-sm text-kelp">Chaque élément « pour », « contre » ou « manquant » renvoie à une ligne de preuve déjà enregistrée. Aucun modèle de langage n’intervient.</p>
      </section>
      <section className="mt-10">
        <h2 className="font-display text-xl">Observations analysées</h2>
        {obs.loading && !obs.data && <Loading />}
        {obs.error && <ErrorNote message={obs.error.message} onRetry={obs.reload} />}
        {obs.data && analysed.length === 0 && (
          <p className="text-sm text-kelp">Aucune observation analysée. Soumettez une observation dans <Link href="/multisense" className="text-lagoon underline underline-offset-2">Multi-Sense</Link> et lancez son analyse.</p>
        )}
        <ul className="mt-2 divide-y divide-shelf/70 border-y border-shelf/70 text-sm">
          {analysed.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <span><Link href={`/multisense/observation?id=${o.id}`} className="underline underline-offset-2">{o.ref} · {o.title}</Link><span className="block text-xs text-kelp">{o.status_label}</span></span>
              <button className="btn btn-quiet" disabled={busy !== null} onClick={() => start(o)}>{busy === o.id ? "Ouverture…" : "Ouvrir un dossier et proposer des hypothèses"}</button>
            </li>
          ))}
        </ul>
        {err && <div className="mt-3"><ErrorNote message={err} /></div>}
        <p className="mt-4 text-sm text-kelp">Les hypothèses vivent dans les dossiers de l’<Link href="/vault" className="text-lagoon underline underline-offset-2">Evidence Vault</Link>, avec leurs résultats et les décisions prises.</p>
      </section>
    </>
  );
}

export default function HypothesesPage() {
  return (
    <>
      <PageTitle title="Hypothesis Generator" intro="Transforme une observation inhabituelle en programme de recherche : hypothèses possibles, preuves pour et contre, données manquantes, analyses à faire et protocole. Une hypothèse n’est jamais présentée comme une découverte." />
      <LoginRequired what="Le Hypothesis Generator"><Generator /></LoginRequired>
    </>
  );
}
