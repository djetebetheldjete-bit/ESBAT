"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import LoginRequired from "@/components/LoginRequired";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import { api, ApiError, downloadFile, formatDate, type Role } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import type { ObsSummary } from "@/lib/types";

interface HResult { outcome: string; text: string; by: string | null; at: string; run_id: string | null }
interface Hyp { id: string; ref: string; kind: string; statement: string; status: string; status_note: string | null; evidence_for: string[]; evidence_against: string[]; missing: string[]; analyses: string[]; protocol: string[]; results: HResult[] }
interface Obs { id: string; ref: string; title: string; status: string; observed_on: string | null; latitude: number | null; longitude: number | null; depth_m: number | null; sequence: { marker: string; length: number } | null; files: { id: string; name: string; sha256: string }[]; identified: { name: string; by: string; note: string } | null; radar: { ref: string; level: string; level_reason: string } | null; last_analysis_run_id: string | null }
interface Analysis { run_id: string; label: string; title: string; status: string; started_at: string; verdict?: string; findings?: string[]; candidates?: { name: string; level: string }[] }
interface Dossier {
  id: string; ref: string; title: string; summary: string | null; status: string; created_by: string | null; created_at: string;
  observations: Obs[]; analyses: Analysis[]; hypotheses: Hyp[];
  references: { id: string; citation: string; doi: string | null; url: string | null; by: string | null }[];
  researchers: string[]; validations: { type: string; subject: string; by: string; detail: string }[];
  history: { action: string; by: string | null; at: string }[];
  report: { reviewed: boolean; label: string; hash: string };
}

const REVIEWERS: Role[] = ["admin", "chercheur", "taxonomiste"];
const H_STATUS: Record<string, { label: string; tone: "ok" | "wait" | "fail" | "muted" }> = {
  ouverte: { label: "Ouverte", tone: "wait" }, soutenue: { label: "Soutenue", tone: "ok" },
  refutee: { label: "Réfutée", tone: "fail" }, non_concluante: { label: "Non concluante", tone: "muted" },
};
const OUTCOME: Record<string, string> = { soutient: "soutient", contredit: "contredit", neutre: "neutre" };
const ACTION: Record<string, string> = {
  creation: "Création", rattachement: "Rattachement", reference: "Référence ajoutée", hypotheses_generees: "Hypothèses proposées",
  resultat: "Résultat enregistré", statut_hypothese: "Décision sur une hypothèse", relecture_rapport: "Relecture du rapport", cloture: "Clôture",
};

function List({ title, items, tone = "" }: { title: string; items: string[]; tone?: string }) {
  if (!items.length) return null;
  return (<div className="mt-2"><p className={`text-xs ${tone || "text-kelp"}`}>{title}</p><ul className="list-disc pl-5 text-sm">{items.map((x) => <li key={x}>{x}</li>)}</ul></div>);
}

function useAction(setD: (d: Dossier) => void) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(path: string, body?: object): Promise<boolean> {
    setBusy(true);
    setErr(null);
    try {
      const r = await api<Dossier | { dossier: Dossier; reason: string | null; created: number }>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined });
      if ("dossier" in r) {
        setD(r.dossier);
        if (r.reason) setErr(r.reason);
        else if (r.created === 0) setErr("Aucune nouvelle hypothèse : celles qui s’appliquent sont déjà ouvertes dans ce dossier.");
      } else setD(r);
      return true;
    } catch (e) {
      setErr((e as ApiError).message);
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { err, busy, run };
}

function HypothesisCard({ h, d, setD, canDecide, open }: { h: Hyp; d: Dossier; setD: (d: Dossier) => void; canDecide: boolean; open: boolean }) {
  const { err, busy, run } = useAction(setD);
  const base = `/vault/dossiers/${d.id}/hypotheses/${h.id}`;
  const s = H_STATUS[h.status] ?? { label: h.status, tone: "muted" as const };
  return (
    <li className="border-t border-shelf/70 py-4">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <p className="max-w-3xl"><span className="mr-2 text-kelp">{h.ref}</span>{h.statement}</p>
        <StatusPill tone={s.tone}>{s.label}</StatusPill>
      </div>
      <List title="Pour" items={h.evidence_for} tone="text-lagoon" />
      <List title="Contre" items={h.evidence_against} tone="text-alert" />
      <List title="Manquant" items={h.missing} />
      <details className="mt-2 text-sm"><summary className="cursor-pointer text-kelp">Analyses proposées et protocole</summary>
        <List title="Analyses" items={h.analyses} /><List title="Protocole" items={h.protocol} />
      </details>
      {h.results.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm">{h.results.map((r, i) => (
          <li key={i} className="border-l-2 border-shelf pl-3"><span className={r.outcome === "soutient" ? "text-lagoon" : r.outcome === "contredit" ? "text-alert" : "text-kelp"}>Résultat qui {OUTCOME[r.outcome]}</span> — {r.text} <span className="text-xs text-kelp">({r.by}, {formatDate(r.at)})</span></li>
        ))}</ul>
      )}
      {h.status_note && <p className="mt-2 text-sm text-kelp">Décision : {h.status_note}</p>}
      {open && (
        <div className="mt-3 flex flex-wrap gap-6 text-sm">
          <form className="min-w-72 flex-1 space-y-2" onSubmit={async (e) => { e.preventDefault(); const f = new FormData(e.currentTarget); const form = e.currentTarget; if (await run(`${base}/results`, { outcome: f.get("outcome"), text: f.get("text") })) form.reset(); }}>
            <p className="text-xs text-kelp">Enregistrer un résultat obtenu (analyse faite, examen d’un spécimen…)</p>
            <select name="outcome" className="field"><option value="soutient">Soutient l’hypothèse</option><option value="contredit">Contredit l’hypothèse</option><option value="neutre">Neutre</option></select>
            <textarea name="text" required minLength={10} maxLength={5000} rows={2} className="field" placeholder="Ce qui a été fait, ce qui a été observé, la référence utilisée" />
            <button className="btn btn-quiet" disabled={busy}>Enregistrer le résultat</button>
          </form>
          {canDecide && (
            <form className="min-w-72 flex-1 space-y-2" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); run(`${base}/status`, { status: f.get("status"), note: f.get("note") }); }}>
              <p className="text-xs text-kelp">Trancher (jamais sur une hypothèse que vous avez ajoutée)</p>
              <select name="status" className="field" defaultValue={h.status}>{Object.entries(H_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</select>
              <textarea name="note" required minLength={10} maxLength={3000} rows={2} className="field" placeholder="Justification de la décision" />
              <button className="btn btn-quiet" disabled={busy}>Enregistrer la décision</button>
            </form>
          )}
        </div>
      )}
      {err && <div className="mt-2"><ErrorNote message={err} /></div>}
    </li>
  );
}

function DossierView({ initial }: { initial: Dossier }) {
  const { user } = useAuth();
  const [d, setD] = useState(initial);
  const { err, busy, run } = useAction(setD);
  const allObs = useApi<{ items: ObsSummary[] }>("/observations");
  const open = d.status === "ouvert";
  const canDecide = !!user && REVIEWERS.includes(user.role);
  const analysed = d.observations.filter((o) => o.last_analysis_run_id);
  const linkable = (allObs.data?.items ?? []).filter((o) => !d.observations.some((x) => x.id === o.id));

  return (
    <>
      <PageTitle title={d.title}>
        <p className="mt-1 text-sm text-kelp">{d.ref} · ouvert par {d.created_by}, {formatDate(d.created_at, false)}{d.status === "clos" ? " · clos" : ""}</p>
        {d.summary && <p className="mt-3">{d.summary}</p>}
      </PageTitle>

      <section className="flex flex-wrap items-center gap-3 rounded-md border border-shelf p-4 text-sm">
        {d.report.reviewed ? <StatusPill tone="ok">{d.report.label}</StatusPill> : <StatusPill tone="wait">{d.report.label}</StatusPill>}
        <button className="btn btn-primary" onClick={() => downloadFile(`/vault/dossiers/${d.id}/report.pdf`, `${d.ref}.pdf`)}>Rapport PDF</button>
        <button className="btn btn-quiet" onClick={() => downloadFile(`/vault/dossiers/${d.id}/export.json`, `${d.ref}.json`)}>Export JSON</button>
        {canDecide && !d.report.reviewed && <button className="btn btn-quiet" disabled={busy} onClick={() => run(`/vault/dossiers/${d.id}/review`)}>Marquer le rapport comme relu</button>}
        {canDecide && open && <button className="btn btn-quiet" disabled={busy} onClick={() => { if (confirm("Clore ce dossier ? Il ne pourra plus être modifié.")) run(`/vault/dossiers/${d.id}/close`); }}>Clore le dossier</button>}
        <span className="w-full break-all text-[11px] text-kelp">Empreinte du contenu {d.report.hash}. La relecture doit être faite par une autre personne que l’auteur ; toute modification ultérieure l’annule.</span>
        {err && <div className="w-full"><ErrorNote message={err} /></div>}
      </section>

      <section className="mt-10">
        <h2 className="font-display text-xl">Observations</h2>
        {d.observations.length === 0 && <p className="text-sm text-kelp">Aucune observation rattachée.</p>}
        <ul className="mt-2 text-sm">
          {d.observations.map((o) => (
            <li key={o.id} className="border-t border-shelf/60 py-3">
              <Link href={`/multisense/observation?id=${o.id}`} className="text-lagoon underline underline-offset-2">{o.ref} · {o.title}</Link>
              <span className="block text-xs text-kelp">
                {o.observed_on ?? "date inconnue"}{o.latitude != null ? `, ${o.latitude.toFixed(4)}, ${o.longitude!.toFixed(4)}` : ""}{o.depth_m != null ? `, ${o.depth_m} m` : ""}
                {o.sequence ? `, ${o.sequence.marker} ${o.sequence.length} pb` : ", sans séquence"}, {o.files.length} fichier(s) original(aux)
              </span>
              {o.identified && <span className="block">Identification validée : <span className="binomial">{o.identified.name}</span> par {o.identified.by}</span>}
              {o.radar && <span className="block text-ocean">Radar {o.radar.ref}, niveau {o.radar.level}</span>}
              {o.files.map((f) => <span key={f.id} className="block break-all text-[11px] text-kelp">{f.name} · sha256 {f.sha256}</span>)}
            </li>
          ))}
        </ul>
        {open && linkable.length > 0 && (
          <form className="mt-3 flex flex-wrap items-end gap-2 text-sm" onSubmit={(e) => { e.preventDefault(); run(`/vault/dossiers/${d.id}/links`, { observation_ids: [new FormData(e.currentTarget).get("obs")] }); }}>
            <label className="min-w-72"><span className="mb-1 block text-kelp">Rattacher une autre observation</span>
              <select name="obs" className="field">{linkable.map((o) => <option key={o.id} value={o.id}>{o.ref} · {o.title}</option>)}</select></label>
            <button className="btn btn-quiet" disabled={busy}>Rattacher</button>
          </form>
        )}
      </section>

      <section className="mt-10">
        <h2 className="font-display text-xl">Analyses</h2>
        {d.analyses.length === 0 ? <p className="text-sm text-kelp">Aucune analyse. Lancez une analyse Multi-Sense depuis une observation, ou un arbre dans Evolutionary Intelligence.</p> : (
          <ul className="mt-2 text-sm">{d.analyses.map((a) => (
            <li key={a.run_id} className="border-t border-shelf/60 py-3">
              <span className="text-kelp">{a.label}</span> · <Link href={`/executions?id=${a.run_id}`} className="underline underline-offset-2">{a.title}</Link> <span className="text-xs text-kelp">({formatDate(a.started_at)})</span>
              {a.verdict && <p className="mt-1">{a.verdict}</p>}
              {a.findings?.map((f) => <p key={f} className="mt-1">{f}</p>)}
            </li>
          ))}</ul>
        )}
      </section>

      <section className="mt-10">
        <h2 className="font-display text-xl">Hypothèses</h2>
        <p className="max-w-3xl text-sm text-kelp">Proposées par des règles explicites à partir des preuves déjà enregistrées. Une hypothèse est une piste de recherche, jamais une découverte ; elle n’est tranchée qu’au vu de résultats enregistrés, par une autre personne que celle qui l’a ajoutée.</p>
        {open && (analysed.length > 0 ? (
          <form className="mt-3 flex flex-wrap items-end gap-2 text-sm" onSubmit={(e) => { e.preventDefault(); run(`/vault/dossiers/${d.id}/hypotheses/generate`, { observation_id: new FormData(e.currentTarget).get("obs") }); }}>
            <label className="min-w-72"><span className="mb-1 block text-kelp">Observation analysée</span>
              <select name="obs" className="field">{analysed.map((o) => <option key={o.id} value={o.id}>{o.ref} · {o.title}</option>)}</select></label>
            <button className="btn btn-primary" disabled={busy}>Proposer des hypothèses</button>
          </form>
        ) : <p className="mt-2 text-sm text-kelp">Aucune observation rattachée n’a encore été analysée par Multi-Sense : le générateur n’a rien sur quoi s’appuyer.</p>)}
        <ul className="mt-3">{d.hypotheses.map((h) => <HypothesisCard key={h.id} h={h} d={d} setD={setD} canDecide={canDecide} open={open} />)}</ul>
      </section>

      <section className="mt-10">
        <h2 className="font-display text-xl">Références bibliographiques</h2>
        {d.references.length === 0 && <p className="text-sm text-kelp">Aucune référence ajoutée.</p>}
        <ul className="mt-2 text-sm">{d.references.map((r) => (
          <li key={r.id} className="border-t border-shelf/60 py-2">{r.citation}
            {r.doi && <> · <a href={`https://doi.org/${r.doi}`} target="_blank" rel="noreferrer" className="text-lagoon underline underline-offset-2">doi:{r.doi}</a></>}
            {r.url && <> · <a href={r.url} target="_blank" rel="noreferrer" className="text-lagoon underline underline-offset-2">lien</a></>}</li>
        ))}</ul>
        {open && (
          <form className="mt-3 grid max-w-3xl gap-2 text-sm md:grid-cols-[2fr_1fr_1fr_auto]" onSubmit={async (e) => { e.preventDefault(); const form = e.currentTarget; const f = new FormData(form); if (await run(`/vault/dossiers/${d.id}/references`, { citation: f.get("citation"), doi: f.get("doi") || null, url: f.get("url") || null })) form.reset(); }}>
            <input name="citation" required minLength={10} maxLength={2000} className="field" placeholder="Auteurs (année). Titre. Revue volume : pages." aria-label="Citation" />
            <input name="doi" maxLength={200} className="field" placeholder="DOI (10.xxxx/…)" aria-label="DOI" />
            <input name="url" maxLength={500} className="field" placeholder="https://…" aria-label="Adresse" />
            <button className="btn btn-quiet" disabled={busy}>Ajouter</button>
          </form>
        )}
      </section>

      <section className="mt-10 grid gap-8 md:grid-cols-2">
        <div>
          <h2 className="font-display text-xl">Validations humaines</h2>
          {d.validations.length === 0 ? <p className="text-sm text-kelp">Aucune validation enregistrée.</p> :
            <ul className="mt-2 text-sm">{d.validations.map((v, i) => <li key={i} className="border-t border-shelf/60 py-2">{v.type} {v.subject} par {v.by} : {v.detail}</li>)}</ul>}
          <h2 className="mt-8 font-display text-xl">Chercheurs impliqués</h2>
          <p className="text-sm">{d.researchers.join(", ") || "—"}</p>
        </div>
        <div>
          <h2 className="font-display text-xl">Historique</h2>
          <p className="text-xs text-kelp">Protégé en base : aucune ligne ne peut être modifiée ni supprimée.</p>
          <ol className="mt-2 text-sm">{d.history.map((h, i) => <li key={i} className="border-t border-shelf/60 py-1.5">{formatDate(h.at)} · {ACTION[h.action] ?? h.action} · {h.by}</li>)}</ol>
        </div>
      </section>
    </>
  );
}

function FromQuery() {
  const id = useSearchParams().get("id");
  const { data, error, loading, reload } = useApi<Dossier>(id ? `/vault/dossiers/${id}` : null);
  if (!id) return <ErrorNote message="Aucun dossier indiqué." />;
  if (loading && !data) return <Loading />;
  if (error) return <ErrorNote message={error.message} onRetry={reload} />;
  return data ? <DossierView key={data.id} initial={data} /> : null;
}

export default function DossierPage() {
  return <LoginRequired what="L’Evidence Vault"><Suspense fallback={<Loading />}><FromQuery /></Suspense></LoginRequired>;
}
