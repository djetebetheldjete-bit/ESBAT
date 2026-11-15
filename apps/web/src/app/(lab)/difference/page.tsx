"use client";

import Link from "next/link";
import { useState } from "react";
import { pct } from "@/components/evidence";
import LoginRequired from "@/components/LoginRequired";
import { ErrorNote, PageTitle } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { fmtInt, type TaxonSummary } from "@/lib/types";

interface Stats { occurrences: number; depth_min_m: number | null; depth_max_m: number | null; year_min: number | null; year_max: number | null }
interface Report {
  taxa: { a: { id: string; name: string; authority: string | null }; b: { id: string; name: string; authority: string | null } };
  classification: { available: boolean; detail: string };
  habitat: Record<string, { a: boolean | null; b: boolean | null }>;
  distribution: { available: boolean; detail?: string; cell_degrees: number; a: Stats; b: Stats; cells: { a: number; b: number; shared: number }; jaccard: number | null };
  genetics: { available: boolean; detail?: string; verdict?: string; references: { a: number; b: number }; intra_max?: { a: number | null; b: number | null }; inter_min?: number; inter_max?: number; gap?: number | null };
  morphology: { detail: string };
  method: string;
  references: string[];
  limits: string[];
}

const HABITAT: Record<string, string> = { marine: "Marin", brackish: "Saumâtre", freshwater: "Eau douce", terrestrial: "Terrestre" };
const yn = (v: boolean | null) => (v == null ? "—" : v ? "oui" : "non");
const range = (a: number | null, b: number | null, unit = "", fmt: (n: number | null) => string = fmtInt) => (a == null ? "—" : `${fmt(a)} à ${fmt(b)}${unit}`);
const plain = (n: number | null) => (n == null ? "—" : String(n));

function ReportView({ r, runId }: { r: Report; runId: string }) {
  const A = r.taxa.a.name, B = r.taxa.b.name;
  const g = r.genetics;
  return (
    <article className="mt-8">
      <h2 className="text-2xl"><span className="binomial">{A}</span> <span className="text-kelp">et</span> <span className="binomial">{B}</span></h2>
      <p className="mt-1 text-sm text-kelp">{r.classification.detail}</p>

      <section className="mt-8">
        <h3 className="font-display text-lg">Génétique (COI)</h3>
        {g.available ? (
          <>
            <p className="mt-2 max-w-3xl border-l-2 border-ocean pl-3">{g.verdict}</p>
            <table className="mt-4 w-full max-w-2xl text-sm">
              <thead className="text-kelp"><tr><th className="py-1 text-left font-normal">Mesure</th><th className="text-right font-normal binomial">{A}</th><th className="text-right font-normal binomial">{B}</th></tr></thead>
              <tbody>
                <tr className="border-t border-shelf/60"><td className="py-1.5">Séquences comparées</td><td className="text-right">{g.references.a}</td><td className="text-right">{g.references.b}</td></tr>
                <tr className="border-t border-shelf/60"><td className="py-1.5">Divergence maximale à l’intérieur du taxon</td><td className="text-right">{pct(g.intra_max?.a)}</td><td className="text-right">{pct(g.intra_max?.b)}</td></tr>
                <tr className="border-t border-shelf/60"><td className="py-1.5">Divergence entre les deux taxons</td><td colSpan={2} className="text-right">{pct(g.inter_min)} à {pct(g.inter_max)}</td></tr>
              </tbody>
            </table>
          </>
        ) : (
          <p className="mt-2 text-sm text-kelp">{g.detail}</p>
        )}
      </section>

      <section className="mt-8">
        <h3 className="font-display text-lg">Répartition et milieu</h3>
        {!r.distribution.available && <p className="mt-1 text-sm text-kelp">{r.distribution.detail}</p>}
        <table className="mt-3 w-full max-w-2xl text-sm">
          <thead className="text-kelp"><tr><th className="py-1 text-left font-normal">Mesure</th><th className="text-right font-normal binomial">{A}</th><th className="text-right font-normal binomial">{B}</th></tr></thead>
          <tbody>
            <tr className="border-t border-shelf/60"><td className="py-1.5">Occurrences importées</td><td className="text-right">{fmtInt(r.distribution.a.occurrences)}</td><td className="text-right">{fmtInt(r.distribution.b.occurrences)}</td></tr>
            <tr className="border-t border-shelf/60"><td className="py-1.5">Cellules de {r.distribution.cell_degrees}° occupées</td><td className="text-right">{r.distribution.cells.a}</td><td className="text-right">{r.distribution.cells.b}</td></tr>
            <tr className="border-t border-shelf/60"><td className="py-1.5">Profondeurs publiées</td><td className="text-right">{range(r.distribution.a.depth_min_m, r.distribution.a.depth_max_m, " m")}</td><td className="text-right">{range(r.distribution.b.depth_min_m, r.distribution.b.depth_max_m, " m")}</td></tr>
            <tr className="border-t border-shelf/60"><td className="py-1.5">Années</td><td className="text-right">{range(r.distribution.a.year_min, r.distribution.a.year_max, "", plain)}</td><td className="text-right">{range(r.distribution.b.year_min, r.distribution.b.year_max, "", plain)}</td></tr>
            {Object.entries(r.habitat).map(([k, v]) => (
              <tr key={k} className="border-t border-shelf/60"><td className="py-1.5">{HABITAT[k]} (WoRMS)</td><td className="text-right">{yn(v.a)}</td><td className="text-right">{yn(v.b)}</td></tr>
            ))}
          </tbody>
        </table>
        {r.distribution.available && <p className="mt-2 text-sm">{r.distribution.cells.shared} cellule(s) en commun ; indice de Jaccard {r.distribution.jaccard?.toLocaleString("fr-FR")}.</p>}
      </section>

      <section className="mt-8">
        <h3 className="font-display text-lg">Morphologie</h3>
        <p className="mt-1 text-sm text-kelp">{r.morphology.detail}</p>
      </section>

      <details className="mt-8 text-xs text-kelp">
        <summary className="cursor-pointer">Méthode, limites et références</summary>
        <p className="mt-2">{r.method}</p>
        <ul className="mt-2 list-disc pl-5">{[...r.limits, ...r.references].map((x) => <li key={x}>{x}</li>)}</ul>
        <Link href={`/executions?id=${runId}`} className="mt-2 inline-block underline">Exécution enregistrée</Link>
      </details>
    </article>
  );
}

function Difference() {
  const taxa = useApi<{ items: TaxonSummary[] }>("/taxa?page_size=100");
  const [report, setReport] = useState<{ results: Report; run_id: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      setReport(await api("/difference", { method: "POST", body: JSON.stringify({ taxon_a: f.get("a"), taxon_b: f.get("b") }) }));
    } catch (err) {
      setError((err as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  const items = taxa.data?.items ?? [];
  return (
    <>
      <PageTitle title="Species Difference" intro="Compare deux taxons du catalogue sur ce qui est publié : classification, milieu, répartition, profondeurs et divergence génétique. Une rubrique sans données est signalée comme manquante, jamais complétée." />
      {items.length < 2 ? (
        <p className="text-sm text-kelp">Il faut au moins deux taxons dans le <Link href="/catalogue" className="text-lagoon underline underline-offset-2">catalogue</Link>.</p>
      ) : (
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3 text-sm">
          {(["a", "b"] as const).map((k, i) => (
            <label key={k} className="min-w-64">
              <span className="mb-1 block text-kelp">Taxon {i + 1}</span>
              <select name={k} className="field" defaultValue={items[i]?.id}>
                {items.map((t) => <option key={t.id} value={t.id}>{t.scientific_name}</option>)}
              </select>
            </label>
          ))}
          <button className="btn btn-primary" disabled={busy}>{busy ? "Comparaison…" : "Comparer"}</button>
        </form>
      )}
      {error && <div className="mt-4"><ErrorNote message={error} /></div>}
      {report && <ReportView r={report.results} runId={report.run_id} />}
    </>
  );
}

export default function DifferencePage() {
  return <LoginRequired what="Species Difference"><Difference /></LoginRequired>;
}
