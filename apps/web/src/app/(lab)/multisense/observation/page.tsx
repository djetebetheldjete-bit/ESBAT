"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { CANDIDATE_LEVEL, LINE_LABEL, pct, RadarLadder, ResultBadge } from "@/components/evidence";
import LoginRequired from "@/components/LoginRequired";
import { ErrorNote, Loading, StatusPill } from "@/components/ui";
import { api, ApiError, downloadFile, formatDate } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import type { ObsSummary, TaxonSummary } from "@/lib/types";

interface Line { key: string; result: string; detail: string; best_url?: string }
interface Candidate { name: string; taxon_id: string | null; origin: string | null; level: string; level_reason: string; lines: Line[] }
interface Results {
  verdict: string;
  candidates: Candidate[];
  sequence_quality: { length: number; ambiguous: number; issues: string[] } | null;
  blast_hits: { accession: string; title: string; identity: number; coverage: number; url: string }[];
  missing_data: string[];
  source_errors: string[];
  method: string;
  references: string[];
  radar: { flagged: boolean; number?: number; level?: string; reasons?: string[] } | null;
}
interface Radar { id: string; ref: string; level: string; level_reason: string; reasons: string[]; checks: { key: string; label: string; result: string; detail: string }[]; review: { status: string; note: string; by: string | null; at: string } | null }
interface Detail extends ObsSummary {
  temperature_c: number | null;
  salinity_psu: number | null;
  habitat: string | null;
  description: string | null;
  morphology: { trait: string; value: string; unit: string | null }[];
  sequence: string | null;
  sequence_marker: string | null;
  sequence_quality: { length: number; ambiguous: number; issues: string[] } | null;
  created_by: { id: string; name: string } | null;
  identification_note: string | null;
  files_detail: { id: string; name: string; kind: string; sha256: string; size: number }[];
  analysis: { run_id: string; status: string; finished_at: string | null; results: Results | null } | null;
  pending_run: { run_id: string; status: string } | null;
  radar: Radar | null;
  history: { action: string; by: string | null; at: string; details: Record<string, unknown> }[];
}

const ACTIONS: Record<string, string> = { creation: "Création", modification: "Modification", analyse: "Analyse Multi-Sense", identification: "Identification validée", relecture_radar: "Relecture du radar" };

function Candidates({ c }: { c: Candidate[] }) {
  if (c.length === 0) return <p className="text-sm text-kelp">Aucun candidat.</p>;
  return (
    <div className="space-y-4">
      {c.map((cand) => {
        const lvl = CANDIDATE_LEVEL[cand.level];
        return (
          <article key={cand.name} className="rounded-md border border-shelf p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h4 className="text-lg">
                {cand.taxon_id ? <Link href={`/catalogue/fiche?id=${cand.taxon_id}`} className="binomial hover:text-lagoon">{cand.name}</Link> : <span className="binomial">{cand.name}</span>}
              </h4>
              <span className={`text-sm font-semibold ${lvl?.cls}`}>{lvl?.label ?? cand.level}</span>
            </div>
            <p className="text-xs text-kelp">{cand.origin}. {cand.level_reason}</p>
            <table className="mt-3 w-full text-sm">
              <tbody>
                {cand.lines.map((l) => (
                  <tr key={l.key} className="border-t border-shelf/60 align-top">
                    <th scope="row" className="w-32 py-2 pr-3 text-left font-normal text-kelp">{LINE_LABEL[l.key] ?? l.key}</th>
                    <td className="w-32 py-2 pr-3"><ResultBadge result={l.result} /></td>
                    <td className="py-2 text-kelp">
                      {l.detail}
                      {l.best_url && <> <a href={l.best_url} target="_blank" rel="noreferrer" className="text-lagoon underline underline-offset-2">référence</a></>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </article>
        );
      })}
    </div>
  );
}

function Identify({ obs, onDone }: { obs: Detail; onDone: () => void }) {
  const taxa = useApi<{ items: TaxonSummary[] }>("/taxa?page_size=100");
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError(null);
    try {
      await api(`/observations/${obs.id}/identify`, { method: "POST", body: JSON.stringify({ taxon_id: f.get("taxon"), note: f.get("note") }) });
      onDone();
    } catch (err) {
      setError((err as ApiError).message);
    }
  }
  return (
    <form onSubmit={submit} className="mt-3 flex flex-wrap items-end gap-3 text-sm">
      <label className="min-w-56">
        <span className="mb-1 block text-kelp">Taxon retenu</span>
        <select name="taxon" required className="field">{taxa.data?.items.map((t) => <option key={t.id} value={t.id}>{t.scientific_name}</option>)}</select>
      </label>
      <label className="min-w-72 flex-1">
        <span className="mb-1 block text-kelp">Justification (examen, caractères, références)</span>
        <input name="note" required minLength={10} maxLength={3000} className="field" />
      </label>
      <button className="btn btn-primary">Valider l’identification</button>
      {error && <p className="w-full text-alert" role="alert">{error}</p>}
    </form>
  );
}

function ObservationView({ id }: { id: string }) {
  const { user } = useAuth();
  const { data: o, error, loading, reload } = useApi<Detail>(`/observations/${id}`);
  const [blast, setBlast] = useState(false);
  const [runErr, setRunErr] = useState<string | null>(null);

  useEffect(() => {
    if (!o?.pending_run) return;
    const t = setInterval(reload, 3000);
    return () => clearInterval(t);
  }, [o?.pending_run, reload]);

  if (loading && !o) return <Loading />;
  if (error) return <ErrorNote message={error.message} onRetry={reload} />;
  if (!o) return null;
  const res = o.analysis?.results;
  const canIdentify = user && ["admin", "taxonomiste"].includes(user.role) && user.id !== o.created_by?.id && o.status !== "identifiee";

  async function analyze() {
    setRunErr(null);
    try {
      await api(`/observations/${id}/analyze`, { method: "POST", body: JSON.stringify({ blast }) });
      reload();
    } catch (err) {
      setRunErr((err as ApiError).message);
    }
  }

  const facts: [string, string | null][] = [
    ["Date", o.observed_on ? formatDate(o.observed_on, false) : null],
    ["Position", o.latitude != null ? `${o.latitude.toFixed(4)}°, ${o.longitude?.toFixed(4)}°` : null],
    ["Profondeur", o.depth_m != null ? `${o.depth_m} m` : null],
    ["Température", o.temperature_c != null ? `${o.temperature_c} °C` : null],
    ["Salinité", o.salinity_psu != null ? `${o.salinity_psu} PSU` : null],
    ["Habitat", o.habitat],
  ];

  return (
    <article>
      <Link href="/multisense" className="text-sm text-lagoon underline underline-offset-2">Multi-Sense</Link>
      <header className="mt-4 flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <p className="text-sm text-kelp">{o.ref}{o.created_by ? `, par ${o.created_by.name}` : ""}</p>
          <h1 className="font-display mt-1 text-[2rem] leading-tight">{o.title}</h1>
        </div>
        <StatusPill tone={o.status === "identifiee" ? "ok" : o.status === "a_verifier" ? "fail" : "muted"}>{o.status_label}</StatusPill>
      </header>
      {o.identified && (
        <p className="mt-4 border-l-2 border-lagoon pl-3 text-sm">
          Identification validée : <Link href={`/catalogue/fiche?id=${o.identified.id}`} className="binomial text-lagoon">{o.identified.name}</Link>. {o.identification_note}
        </p>
      )}

      <div className="mt-8 grid gap-10 lg:grid-cols-2">
        <section aria-labelledby="donnees" className="text-sm">
          <h2 id="donnees" className="font-display text-xl">Données relevées</h2>
          <dl className="mt-3 grid grid-cols-[8rem_1fr] gap-y-1.5">
            {facts.map(([k, v]) => (
              <div key={k} className="contents"><dt className="text-kelp">{k}</dt><dd className={v ? "" : "text-kelp"}>{v ?? "non renseigné"}</dd></div>
            ))}
          </dl>
          {o.description && <p className="mt-3">{o.description}</p>}
          {o.morphology.length > 0 && (
            <>
              <h3 className="mt-5 text-kelp">Mesures morphologiques</h3>
              <ul className="mt-1">{o.morphology.map((m, i) => <li key={i}>{m.trait} : {m.value} {m.unit}</li>)}</ul>
            </>
          )}
          {o.files_detail.length > 0 && (
            <>
              <h3 className="mt-5 text-kelp">Médias originaux</h3>
              <ul className="mt-1 space-y-1">
                {o.files_detail.map((f) => (
                  <li key={f.id}><button className="text-lagoon underline underline-offset-2" onClick={() => downloadFile(`/files/${f.id}/download`, f.name)}>{f.name}</button> <span className="text-xs text-kelp">sha256 {f.sha256.slice(0, 12)}…</span></li>
                ))}
              </ul>
            </>
          )}
        </section>
        <section aria-labelledby="adn" className="text-sm">
          <h2 id="adn" className="font-display text-xl">Séquence d’ADN</h2>
          {o.sequence ? (
            <>
              <p className="mt-2 text-kelp">{o.sequence_marker}, {o.sequence_quality?.length} pb, {o.sequence_quality?.ambiguous} base(s) ambiguë(s)</p>
              {o.sequence_quality?.issues.map((i) => <p key={i} className="text-n-prevision">{i}</p>)}
              <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap break-all rounded-md bg-deep/60 p-3 font-mono text-[11px] text-kelp">{o.sequence}</pre>
            </>
          ) : (
            <p className="mt-2 text-kelp">Aucune séquence. L’ADN est souvent la preuve la plus discriminante.</p>
          )}
        </section>
      </div>

      <section aria-labelledby="analyse" className="mt-12">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 id="analyse" className="font-display text-xl">Analyse Multi-Sense</h2>
          <div className="flex flex-wrap items-center gap-4 text-sm">
            {o.sequence && (
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={blast} onChange={(e) => setBlast(e.target.checked)} />
                Comparer aussi à toute la base GenBank (BLAST, plusieurs minutes)
              </label>
            )}
            <button className="btn btn-primary" onClick={analyze} disabled={Boolean(o.pending_run)}>
              {o.pending_run ? "Analyse en cours…" : res ? "Relancer l’analyse" : "Lancer l’analyse"}
            </button>
          </div>
        </div>
        {runErr && <p className="mt-2 text-sm text-alert" role="alert">{runErr}</p>}
        {!res && !o.pending_run && <p className="mt-3 text-sm text-kelp">Pas encore analysée.</p>}
        {res && (
          <div className="mt-4 space-y-6">
            <p className="max-w-3xl border-l-2 border-ocean pl-3">{res.verdict}</p>
            {res.source_errors.length > 0 && <ErrorNote message={"Sources indisponibles pendant l’analyse : " + res.source_errors.join(" ; ")} />}
            <Candidates c={res.candidates} />
            {res.blast_hits.length > 0 && (
              <div>
                <h3 className="font-display text-lg">Correspondances BLAST (GenBank)</h3>
                <table className="mt-2 w-full text-sm">
                  <thead className="text-kelp"><tr><th className="py-1 text-left font-normal">Séquence</th><th className="text-right font-normal">Identité</th><th className="text-right font-normal">Couverture</th></tr></thead>
                  <tbody>{res.blast_hits.map((h) => (
                    <tr key={h.accession} className="border-t border-shelf/60"><td className="py-1.5"><a href={h.url} target="_blank" rel="noreferrer" className="hover:text-lagoon">{h.accession}</a> <span className="text-kelp">{h.title}</span></td><td className="text-right">{pct(h.identity)}</td><td className="text-right">{pct(h.coverage, 0)}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            )}
            <div>
              <h3 className="font-display text-lg">Données manquantes</h3>
              <ul className="mt-1 list-disc pl-5 text-sm text-kelp">{res.missing_data.map((m) => <li key={m}>{m}</li>)}</ul>
            </div>
            <details className="text-xs text-kelp">
              <summary className="cursor-pointer">Méthode et références</summary>
              <p className="mt-2">{res.method}</p>
              <ul className="mt-2 list-disc pl-5">{res.references.map((r) => <li key={r}>{r}</li>)}</ul>
              {o.analysis && <Link href={`/executions?id=${o.analysis.run_id}`} className="mt-2 inline-block underline">Exécution, sources lues et empreintes</Link>}
            </details>
          </div>
        )}
      </section>

      {o.radar && (
        <section aria-labelledby="radar" className="mt-12 rounded-md border border-shelf p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="radar" className="font-display text-xl">Signalée par l’Unknown Life Radar ({o.radar.ref})</h2>
            <RadarLadder level={o.radar.level} />
          </div>
          <ul className="mt-2 list-disc pl-5 text-sm">{o.radar.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
          <p className="mt-2 text-sm text-kelp">{o.radar.level_reason}</p>
          <Link href="/radar" className="mt-3 inline-block text-sm text-lagoon underline underline-offset-2">Voir le dossier et les explications testées</Link>
        </section>
      )}

      {canIdentify && (
        <section className="mt-12 border-t border-shelf pt-6">
          <h2 className="font-display text-xl">Valider une identification</h2>
          <p className="mt-1 max-w-2xl text-sm text-kelp">Réservé à un taxonomiste autre que l’auteur. La décision et sa justification entrent dans l’historique.</p>
          <Identify obs={o} onDone={reload} />
        </section>
      )}

      <section className="mt-12">
        <h2 className="font-display text-xl">Historique</h2>
        <ol className="mt-2 space-y-1 text-sm">
          {o.history.map((h, i) => <li key={i}><span className="text-kelp">{formatDate(h.at)}</span> {ACTIONS[h.action] ?? h.action}{h.by ? `, ${h.by}` : ""}</li>)}
        </ol>
      </section>
    </article>
  );
}

function FromQuery() {
  const id = useSearchParams().get("id");
  return id ? <ObservationView id={id} /> : <ErrorNote message="Aucune observation indiquée." />;
}

export default function Page() {
  return <LoginRequired what="Multi-Sense"><Suspense fallback={<Loading />}><FromQuery /></Suspense></LoginRequired>;
}
