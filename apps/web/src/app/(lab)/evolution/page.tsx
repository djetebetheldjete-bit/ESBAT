"use client";

import Link from "next/link";
import { useState } from "react";
import { pct } from "@/components/evidence";
import LoginRequired from "@/components/LoginRequired";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import { api, ApiError, formatDate } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { ObsSummary, TaxonSummary } from "@/lib/types";

interface Leaf { key: string; label: string; species: string | null; kind: "reference" | "observation"; accession?: string; url?: string; source?: string }
interface Node { length: number; leaf?: Leaf; children?: Node[] }
interface Tree {
  tree: Node; newick: string; leaves: number;
  monophyly: { species: string; sequences: number; monophyletic: boolean; intruders: string[]; observations_inside: string[]; max_intra_k2p: number }[];
  concordance: { species: string; nearest: string; mean_k2p: number; same_genus: boolean; incongruent: boolean }[];
  observations: { label: string; nearest: { label: string; k2p: number }[] }[];
  findings: string[]; notes: string[]; method: string; limits: string[]; references: string[];
}
interface TreeRun { run_id: string; title: string; status: string; started_at: string; results: Tree | null; error: string | null }

/** Phylogramme rectangulaire : abscisse = distance K2P cumulée depuis la racine, une ligne par séquence. */
function Phylogram({ root }: { root: Node }) {
  const ROW = 18, LEFT = 8, WIDTH = 560, LABEL = 300;
  const tips: { y: number; x: number; leaf: Leaf }[] = [];
  const lines: { x1: number; y1: number; x2: number; y2: number }[] = [];
  let maxDepth = 0;
  const depth = (n: Node, d: number) => {
    const here = d + n.length;
    maxDepth = Math.max(maxDepth, here);
    n.children?.forEach((c) => depth(c, here));
  };
  depth(root, -root.length);
  const sx = (d: number) => LEFT + (maxDepth > 0 ? (d / maxDepth) * WIDTH : 0);
  let row = 0;
  const walk = (n: Node, parentD: number): number => {
    const d = parentD + n.length;
    let y: number;
    if (n.leaf) {
      y = 14 + row++ * ROW;
      tips.push({ y, x: sx(d), leaf: n.leaf });
    } else {
      const ys = n.children!.map((c) => walk(c, d));
      y = (Math.min(...ys) + Math.max(...ys)) / 2;
      lines.push({ x1: sx(d), y1: Math.min(...ys), x2: sx(d), y2: Math.max(...ys) });
    }
    lines.push({ x1: sx(parentD), y1: y, x2: sx(d), y2: y });
    return y;
  };
  walk(root, -root.length);
  const h = 14 + row * ROW + 30;
  const scale = maxDepth > 0 ? Math.pow(10, Math.floor(Math.log10(maxDepth / 2))) : 0;
  return (
    <figure className="mt-4 overflow-x-auto rounded-md border border-shelf bg-deep/40 p-3">
      <svg width={LEFT + WIDTH + LABEL} height={h} role="img" aria-label="Arbre de distances génétiques">
        {lines.map((l, i) => <line key={i} {...l} stroke="var(--color-kelp)" strokeWidth={1.2} />)}
        {tips.map((t) => (
          <g key={t.leaf.key}>
            <circle cx={t.x} cy={t.y} r={t.leaf.kind === "observation" ? 4 : 2.2} fill={t.leaf.kind === "observation" ? "var(--color-ocean)" : "var(--color-lagoon)"} />
            <text x={t.x + 8} y={t.y + 4} fontSize={12} fill={t.leaf.kind === "observation" ? "var(--color-ocean)" : "var(--color-foam)"}>
              {t.leaf.species ? <tspan fontStyle="italic">{t.leaf.species}</tspan> : null}
              {t.leaf.species ? ` ${t.leaf.accession ?? ""}` : t.leaf.label}
            </text>
          </g>
        ))}
        {scale > 0 && (
          <g transform={`translate(${LEFT},${h - 14})`}>
            <line x1={0} x2={(scale / maxDepth) * WIDTH} y1={0} y2={0} stroke="var(--color-foam)" />
            <text x={(scale / maxDepth) * WIDTH + 6} y={4} fontSize={11} fill="var(--color-kelp)">{scale.toLocaleString("fr-FR")} substitution par site (K2P)</text>
          </g>
        )}
      </svg>
      <figcaption className="mt-2 text-xs text-kelp">Enracinement au point médian. Points orange : observations de la plateforme ; points bleus : séquences de référence publiées.</figcaption>
    </figure>
  );
}

function TreeView({ run }: { run: TreeRun }) {
  const r = run.results;
  const [copied, setCopied] = useState(false);
  if (!r) return <ErrorNote message={run.error ?? "Aucun résultat enregistré pour cette exécution."} />;
  return (
    <article className="mt-8">
      <h2 className="font-display text-2xl">{run.title}</h2>
      <p className="text-sm text-kelp">{r.leaves} séquences, {formatDate(run.started_at)}. <Link href={`/executions?id=${run.run_id}`} className="underline underline-offset-2">Exécution enregistrée</Link></p>
      <ul className="mt-4 max-w-3xl space-y-2">{r.findings.map((f) => <li key={f} className="border-l-2 border-ocean pl-3">{f}</li>)}</ul>
      {r.notes.length > 0 && <ul className="mt-3 text-sm text-kelp">{r.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
      <Phylogram root={r.tree} />

      {r.observations.length > 0 && (
        <section className="mt-8">
          <h3 className="font-display text-lg">Placement des observations</h3>
          <p className="text-sm text-kelp">Les trois références les plus proches (distance K2P). Un placement n’est pas une identification : seule la validation d’un taxonomiste en fait une.</p>
          <ul className="mt-2 text-sm">
            {r.observations.map((o) => (
              <li key={o.label} className="border-t border-shelf/60 py-2"><span className="text-ocean">{o.label}</span> : {o.nearest.map((n) => `${n.label} (${pct(n.k2p)})`).join(" ; ")}</li>
            ))}
          </ul>
        </section>
      )}

      <section className="mt-8">
        <h3 className="font-display text-lg">Monophylie et concordance avec la classification</h3>
        <table className="mt-3 w-full max-w-3xl text-sm">
          <thead className="text-kelp"><tr><th className="py-1 text-left font-normal">Espèce</th><th className="text-right font-normal">Séquences</th><th className="text-right font-normal">Divergence interne max.</th><th className="pl-4 text-left font-normal">Groupe</th><th className="pl-4 text-left font-normal">Espèce la plus proche</th></tr></thead>
          <tbody>
            {r.monophyly.map((m) => {
              const c = r.concordance.find((x) => x.species === m.species);
              return (
                <tr key={m.species} className="border-t border-shelf/60 align-top">
                  <td className="py-1.5 binomial">{m.species}</td>
                  <td className="text-right">{m.sequences}</td>
                  <td className="text-right">{pct(m.max_intra_k2p)}</td>
                  <td className="pl-4">{m.monophyletic ? <StatusPill tone="ok">Monophylétique</StatusPill> : <StatusPill tone="fail">Non monophylétique</StatusPill>}
                    {m.observations_inside.length > 0 && <span className="block text-xs text-kelp">contient {m.observations_inside.join(", ")}</span>}</td>
                  <td className="pl-4">{c ? <><span className="binomial">{c.nearest}</span> <span className="text-kelp">({pct(c.mean_k2p)})</span>{c.incongruent && <span className="block text-xs text-alert">hors du genre</span>}</> : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {r.monophyly.length === 0 && <p className="text-sm text-kelp">Aucune espèce représentée par au moins deux séquences.</p>}
      </section>

      <details className="mt-8 text-xs text-kelp">
        <summary className="cursor-pointer">Méthode, limites, références et Newick</summary>
        <p className="mt-2">{r.method}</p>
        <ul className="mt-2 list-disc pl-5">{[...r.limits, ...r.references].map((x) => <li key={x}>{x}</li>)}</ul>
        <pre className="mt-3 max-h-40 overflow-auto whitespace-pre-wrap break-all rounded bg-deep p-2 text-[11px]">{r.newick}</pre>
        <button className="btn btn-quiet mt-2" onClick={() => navigator.clipboard.writeText(r.newick).then(() => setCopied(true))}>{copied ? "Copié" : "Copier le Newick"}</button>
      </details>
    </article>
  );
}

function Evolution() {
  const taxa = useApi<{ items: TaxonSummary[] }>("/taxa?page_size=100");
  const obs = useApi<{ items: ObsSummary[] }>("/observations");
  const history = useApi<{ items: { run_id: string; title: string; status: string; started_at: string; leaves: number | null }[] }>("/evolution/trees");
  const [run, setRun] = useState<TreeRun | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body = { title: (f.get("title") as string) || null, taxon_ids: f.getAll("taxa"), observation_ids: f.getAll("obs") };
    setBusy(true);
    setError(null);
    try {
      setRun(await api<TreeRun>("/evolution/trees", { method: "POST", body: JSON.stringify(body) }));
      history.reload();
    } catch (err) {
      setError((err as ApiError).message);
    } finally {
      setBusy(false);
    }
  }

  async function open(id: string) {
    setError(null);
    try { setRun(await api<TreeRun>(`/evolution/trees/${id}`)); } catch (err) { setError((err as ApiError).message); }
  }

  const species = taxa.data?.items ?? [];
  const seqObs = (obs.data?.items ?? []).filter((o) => o.has_sequence);
  return (
    <>
      <PageTitle title="Evolutionary Intelligence" intro="Construit un arbre de distances à partir des séquences COI réellement enregistrées : références publiées (GenBank, BOLD) importées dans le catalogue et séquences des observations. Il vérifie si chaque espèce forme un groupe à part et si la génétique concorde avec la classification." />
      {(taxa.loading || obs.loading) && <Loading />}
      {taxa.data && (taxa.data.items.length === 0 ? (
        <p className="text-sm text-kelp">Le catalogue est vide. Importez des espèces depuis WoRMS, puis leurs séquences de référence depuis leur <Link href="/catalogue" className="text-lagoon underline underline-offset-2">fiche</Link>.</p>
      ) : (
        <form onSubmit={submit} className="grid max-w-4xl gap-5 text-sm md:grid-cols-2">
          <fieldset>
            <legend className="mb-1 text-kelp">Espèces (10 séquences de référence au plus par espèce)</legend>
            <div className="max-h-64 overflow-auto rounded-md border border-shelf p-2">
              {species.map((t) => (
                <label key={t.id} className="flex items-center gap-2 py-0.5"><input type="checkbox" name="taxa" value={t.id} /><span className="binomial">{t.scientific_name}</span></label>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend className="mb-1 text-kelp">Observations avec séquence (facultatif)</legend>
            <div className="max-h-64 overflow-auto rounded-md border border-shelf p-2">
              {seqObs.length === 0 ? <p className="text-kelp">Aucune observation avec séquence.</p> : seqObs.map((o) => (
                <label key={o.id} className="flex items-center gap-2 py-0.5"><input type="checkbox" name="obs" value={o.id} />{o.ref} · {o.title}</label>
              ))}
            </div>
          </fieldset>
          <label className="md:col-span-2"><span className="mb-1 block text-kelp">Titre (facultatif)</span><input name="title" className="field" maxLength={300} /></label>
          <div className="md:col-span-2"><button className="btn btn-primary" disabled={busy}>{busy ? "Calcul de l’arbre…" : "Construire l’arbre"}</button>
            <span className="ml-3 text-xs text-kelp">Au moins 3 séquences comparables sur 300 positions.</span></div>
        </form>
      ))}
      {error && <div className="mt-4"><ErrorNote message={error} /></div>}
      {run && <TreeView run={run} />}
      {history.data && history.data.items.length > 0 && (
        <section className="mt-12">
          <h2 className="font-display text-xl">Arbres enregistrés</h2>
          <ul className="mt-2 divide-y divide-shelf/70 border-y border-shelf/70 text-sm">
            {history.data.items.map((h) => (
              <li key={h.run_id} className="flex flex-wrap justify-between gap-3 py-2">
                <button className="text-left text-lagoon underline underline-offset-2" onClick={() => open(h.run_id)}>{h.title}</button>
                <span className="text-kelp">{h.leaves ?? "—"} séquences, {formatDate(h.started_at)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

export default function EvolutionPage() {
  return <LoginRequired what="Evolutionary Intelligence"><Evolution /></LoginRequired>;
}
