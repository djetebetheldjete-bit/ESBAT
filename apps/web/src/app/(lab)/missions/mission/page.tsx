"use client";

import type { FeatureCollection } from "geojson";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import LoginRequired from "@/components/LoginRequired";
import MissionForm, { type Waypoint } from "@/components/MissionForm";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import WorldMap, { escapeHtml } from "@/components/WorldMap";
import { api, ApiError, formatDate } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { fmtInt } from "@/lib/types";
import { MISSION_TONE as TONE } from "@/lib/missions";
import NoteAction from "@/components/NoteAction";

interface Analysis {
  area: { km2: number | null };
  occurrences: { total: number; taxa: number; datasets: number; year_min: number | null; year_max: number | null; depth_min_m: number | null; depth_max_m: number | null };
  top_taxa: { name: string; sensitive: boolean; count: number }[];
  gaps: { cell_degrees: number; cells_total: number; cells_empty: number; empty: { lon: number; lat: number }[] };
  targets: { name: string; in_area: number; imported: number; depth_min_m: number | null; depth_max_m: number | null; depth_overlap: boolean | null; last_year: number | null; note: string | null }[];
  observations: { id: string; ref: string; title: string; radar: string | null; targeted: boolean }[];
  findings: string[]; missing: string[]; method: string; limits: string[];
}
interface Check { key: string; label: string; critical: boolean; signed: boolean; signatures: { by: string; at: string; note: string; reference: string | null }[] }
interface Mission {
  id: string; ref: string; title: string; objective: string; status: string; status_label: string;
  area: GeoJSON.Feature; bbox: { lon_min: number; lat_min: number; lon_max: number; lat_max: number };
  min_depth_m: number; max_depth_m: number; start_date: string | null; end_date: string | null;
  vehicle: { id: string; name: string; status: string; max_depth_m: number | null } | null;
  targets: { id: string; name: string }[]; target_observations: { id: string; ref: string; title: string }[];
  waypoints: Waypoint[]; waypoint_checks: { index: number; problems: string[] }[];
  analysis: { run_id: string; at: string; results: Analysis | null; error: string | null } | null;
  checks: Check[]; created_by: string | null; created_by_id: string | null; approved_by: string | null; approved_at: string | null; report: string | null;
  history: { action: string; by: string | null; at: string; details: { note?: string; controle?: string } }[];
}

const ACTION: Record<string, string> = { creation: "Création", modification: "Modification", analyse: "Préparation calculée", soumission: "Soumission", approbation: "Approbation", renvoi: "Renvoi à l’auteur", controle: "Contrôle signé", prete: "Déclarée prête", debut: "Début", fin: "Fin", annulation: "Annulation" };
const fr = (n: number) => n.toLocaleString("fr-FR", { maximumFractionDigits: 6 });
const lat = (n: number) => `${fr(Math.abs(n))}° ${n < 0 ? "S" : "N"}`;
const lon = (n: number) => `${fr(Math.abs(n))}° ${n < 0 ? "O" : "E"}`;
const WP_ACTION: Record<string, string> = { transit: "Transit", observation: "Observation", prelevement: "Prélèvement" };

function MissionView({ initial }: { initial: Mission }) {
  const { user } = useAuth();
  const [m, setM] = useState(initial);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const mine = user?.id === m.created_by_id;
  const approver = user && ["admin", "chercheur"].includes(user.role);
  const signer = user && ["admin", "chercheur", "taxonomiste"].includes(user.role);
  const res = m.analysis?.results ?? null;

  async function act(path: string, body?: object) {
    setBusy(true);
    setErr(null);
    try { setM(await api<Mission>(`/missions/${m.id}${path}`, { method: "POST", body: body ? JSON.stringify(body) : undefined })); return true; }
    catch (e) { setErr(e as ApiError); return false; }
    finally { setBusy(false); }
  }

  const points = useMemo<FeatureCollection>(() => ({
    type: "FeatureCollection",
    features: m.waypoints.map((w, i) => ({ type: "Feature", geometry: { type: "Point", coordinates: [w.lon, w.lat] }, properties: { n: i + 1, depth: w.depth_m, action: WP_ACTION[w.action], note: w.note ?? "" } })),
  }), [m.waypoints]);
  const areas = useMemo<FeatureCollection>(() => ({ type: "FeatureCollection", features: [m.area] }), [m.area]);

  if (editing) return (
    <>
      <PageTitle title={`Modifier ${m.ref}`} />
      <MissionForm path={`/missions/${m.id}`} method="PUT" submitLabel="Enregistrer" onSaved={(x) => { setM(x as unknown as Mission); setEditing(false); }}
        initial={{ ...m, ...m.bbox, vehicle_id: m.vehicle?.id ?? null, target_taxon_ids: m.targets.map((t) => t.id), target_observation_ids: m.target_observations.map((o) => o.id) }} />
      <button className="btn btn-quiet mt-4" onClick={() => setEditing(false)}>Annuler</button>
    </>
  );

  return (
    <>
      <PageTitle title={m.title}>
        <p className="mt-1 flex flex-wrap items-center gap-3 text-sm text-kelp">{m.ref} · {m.created_by} <StatusPill tone={TONE[m.status]}>{m.status_label}</StatusPill></p>
        <p className="mt-3">{m.objective}</p>
        <p className="mt-2 text-sm text-kelp">
          {lat(m.bbox.lat_min)} à {lat(m.bbox.lat_max)}, {lon(m.bbox.lon_min)} à {lon(m.bbox.lon_max)} · {fr(m.min_depth_m)} à {fr(m.max_depth_m)} m
          {m.start_date ? ` · ${formatDate(m.start_date, false)}${m.end_date ? ` au ${formatDate(m.end_date, false)}` : ""}` : ""}
          {" · "}véhicule : {m.vehicle ? `${m.vehicle.name} (${m.vehicle.status})` : "aucun"}
        </p>
      </PageTitle>

      <section className="flex flex-wrap gap-3 rounded-md border border-shelf p-4 text-sm">
        {m.status === "brouillon" && (mine || user?.role === "admin") && <>
          <button className="btn btn-quiet" onClick={() => setEditing(true)}>Modifier</button>
          <button className="btn btn-quiet" disabled={busy} onClick={() => act("/analyze")}>{busy ? "Calcul…" : m.analysis ? "Recalculer la préparation" : "Calculer la préparation"}</button>
          <button className="btn btn-primary" disabled={busy || !m.analysis} onClick={() => act("/submit")}>Soumettre pour approbation</button>
        </>}
        {m.status === "soumise" && approver && !mine && <>
          <NoteAction primary label="Approuver" prompt="Motif de l’approbation" disabled={busy} onConfirm={(n) => act("/review", { decision: "approuver", note: n })} />
          <NoteAction label="Renvoyer à l’auteur" prompt="Ce qu’il faut revoir" disabled={busy} onConfirm={(n) => act("/review", { decision: "renvoyer", note: n })} />
        </>}
        {m.status === "soumise" && (mine || !approver) && <span className="text-kelp">En attente d’approbation par un chercheur ou un administrateur autre que l’auteur.</span>}
        {m.status === "approuvee" && approver && <button className="btn btn-primary" disabled={busy} onClick={() => act("/ready")}>Déclarer prête</button>}
        {m.status === "prete" && approver && <button className="btn btn-primary" disabled={busy} onClick={() => act("/start")}>Commencer la mission</button>}
        {m.status === "en_cours" && approver && <NoteAction primary label="Terminer" prompt="Compte rendu de fin de mission" disabled={busy} onConfirm={(n) => act("/finish", { note: n })} />}
        {!["terminee", "annulee"].includes(m.status) && (mine || approver) && <NoteAction label="Annuler la mission" prompt="Motif de l’annulation" disabled={busy} onConfirm={(n) => act("/cancel", { note: n })} />}
        {m.status === "en_cours" && <Link href="/deep" className="btn btn-quiet">Passerelle TAXONOMIA DEEP</Link>}
        {err && <div role="alert" className="w-full rounded-md border border-alert/50 bg-alert/5 px-4 py-3 text-alert">{err.message}{err.problems.length > 0 && <ul className="mt-1 list-disc pl-5">{err.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>}
      </section>

      <section className="mt-8">
        <WorldMap points={points} areas={areas} height={380} label="Zone et points de passage de la mission"
          popup={(p) => `Point ${p.n} · ${escapeHtml(p.action)}<br>${p.depth} m${p.note ? `<br><span style="color:#8d98ab">${escapeHtml(p.note)}</span>` : ""}`} />
        {m.waypoints.length > 0 && (
          <table className="mt-4 w-full text-sm">
            <thead className="text-kelp"><tr><th className="py-1 text-left font-normal">Point</th><th className="text-right font-normal">Latitude</th><th className="text-right font-normal">Longitude</th><th className="text-right font-normal">Profondeur</th><th className="pl-4 text-left font-normal">Action</th><th className="pl-4 text-left font-normal">Vérification</th></tr></thead>
            <tbody>{m.waypoints.map((w, i) => {
              const pb = m.waypoint_checks[i]?.problems ?? [];
              return (
                <tr key={i} className="border-t border-shelf/60 align-top">
                  <td className="py-1.5">{i + 1}</td><td className="text-right">{fr(w.lat)}</td><td className="text-right">{fr(w.lon)}</td><td className="text-right">{fr(w.depth_m)} m</td>
                  <td className="pl-4">{WP_ACTION[w.action]}{w.note ? <span className="block text-xs text-kelp">{w.note}</span> : null}</td>
                  <td className="pl-4">{pb.length === 0 ? <span className="text-lagoon">conforme</span> : pb.map((p) => <span key={p} className={`block text-xs ${p.startsWith("prélèvement") ? "text-n-prevision" : "text-alert"}`}>{p}</span>)}</td>
                </tr>);
            })}</tbody>
          </table>
        )}
      </section>

      <section className="mt-10">
        <h2 className="font-display text-xl">Préparation</h2>
        {!m.analysis && <p className="text-sm text-kelp">Pas encore calculée (ou à recalculer après modification).</p>}
        {res && (
          <>
            <p className="text-xs text-kelp">Calculée le {formatDate(m.analysis!.at)} · <Link href={`/executions?id=${m.analysis!.run_id}`} className="underline underline-offset-2">exécution enregistrée</Link>{res.area.km2 ? ` · zone de ${fmtInt(res.area.km2)} km²` : ""}</p>
            <ul className="mt-3 max-w-3xl space-y-2">{res.findings.map((f) => <li key={f} className="border-l-2 border-ocean pl-3">{f}</li>)}</ul>
            <div className="mt-6 grid gap-8 md:grid-cols-2">
              <div>
                <h3 className="font-display text-lg">Ce que le catalogue contient dans la zone</h3>
                <p className="mt-1 text-sm">{fmtInt(res.occurrences.total)} occurrence(s), {res.occurrences.taxa} taxon(s), {res.occurrences.datasets} jeu(x) de données
                  {res.occurrences.year_min ? `, ${res.occurrences.year_min} à ${res.occurrences.year_max}` : ""}{res.occurrences.depth_max_m != null ? `, profondeurs publiées ${res.occurrences.depth_min_m ?? "?"} à ${res.occurrences.depth_max_m} m` : ""}.</p>
                <ul className="mt-2 text-sm">{res.top_taxa.map((t) => <li key={t.name} className="flex justify-between border-t border-shelf/60 py-1"><span className="binomial">{t.name}{t.sensitive && <span className="ml-2 font-sans text-xs not-italic text-n-prevision">sensible</span>}</span><span>{fmtInt(t.count)}</span></li>)}</ul>
                <p className="mt-3 text-sm">{res.gaps.cells_empty} cellule(s) de {fr(res.gaps.cell_degrees)}° sur {res.gaps.cells_total} sans aucune occurrence dans le catalogue.</p>
              </div>
              <div>
                <h3 className="font-display text-lg">Espèces ciblées</h3>
                {res.targets.length === 0 ? <p className="text-sm text-kelp">Aucune.</p> : (
                  <ul className="mt-2 text-sm">{res.targets.map((t) => (
                    <li key={t.name} className="border-t border-shelf/60 py-2"><span className="binomial">{t.name}</span> : {t.in_area} occurrence(s) dans la zone sur {t.imported} importée(s)
                      {t.depth_max_m != null && <>, profondeurs publiées {t.depth_min_m ?? "?"} à {t.depth_max_m} m</>}
                      {t.note && <span className="block text-xs text-n-prevision">{t.note}</span>}</li>))}</ul>
                )}
                <h3 className="mt-6 font-display text-lg">Observations dans la zone</h3>
                {res.observations.length === 0 ? <p className="text-sm text-kelp">Aucune.</p> : (
                  <ul className="mt-2 text-sm">{res.observations.map((o) => <li key={o.id} className="border-t border-shelf/60 py-1.5"><Link href={`/multisense/observation?id=${o.id}`} className="underline underline-offset-2">{o.ref} · {o.title}</Link>{o.radar && <span className="ml-2 text-ocean">{o.radar}</span>}{o.targeted && <span className="ml-2 text-xs text-kelp">ciblée</span>}</li>)}</ul>
                )}
              </div>
            </div>
            <details className="mt-6 text-xs text-kelp"><summary className="cursor-pointer">Données manquantes, méthode et limites</summary>
              <ul className="mt-2 list-disc pl-5">{[...res.missing, res.method, ...res.limits].map((x) => <li key={x}>{x}</li>)}</ul></details>
          </>
        )}
      </section>

      <section className="mt-10">
        <h2 className="font-display text-xl">Contrôles avant plongée</h2>
        <p className="max-w-3xl text-sm text-kelp">Signés après approbation. Les contrôles de sécurité (navigation, communications, système de sécurité indépendant) sont signés par une autre personne que l’auteur de la mission.</p>
        <ul className="mt-3">{m.checks.map((c) => (
          <li key={c.key} className="border-t border-shelf/70 py-3 text-sm">
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <span className="max-w-3xl">{c.label}{c.critical && <span className="ml-2 text-xs text-ocean">sécurité</span>}</span>
              {c.signed ? <StatusPill tone="ok">Signé</StatusPill> : <StatusPill tone="muted">À signer</StatusPill>}
            </div>
            {c.signatures.map((s, i) => <p key={i} className="mt-1 text-xs text-kelp">{s.by}, {formatDate(s.at)} : {s.note}{s.reference ? ` (réf. ${s.reference})` : ""}</p>)}
            {m.status === "approuvee" && signer && !(c.critical && mine) && (
              <form className="mt-2 flex flex-wrap gap-2" onSubmit={async (e) => { e.preventDefault(); const form = e.currentTarget; const f = new FormData(form); if (await act("/checks", { key: c.key, note: f.get("note"), reference: f.get("reference") || null })) form.reset(); }}>
                <input name="note" required minLength={10} maxLength={3000} className="field min-w-72 flex-1" placeholder="Ce qui a été vérifié, et comment" aria-label="Constat" />
                <input name="reference" maxLength={500} className="field w-56" placeholder="Référence (facultatif)" aria-label="Référence" />
                <button className="btn btn-quiet" disabled={busy}>Signer</button>
              </form>
            )}
          </li>))}</ul>
      </section>

      {m.report && <section className="mt-10"><h2 className="font-display text-xl">Compte rendu</h2><p className="mt-2 max-w-3xl">{m.report}</p></section>}

      <section className="mt-10">
        <h2 className="font-display text-xl">Historique</h2>
        <p className="text-xs text-kelp">Protégé en base : aucune ligne ne peut être modifiée ni supprimée.</p>
        <ol className="mt-2 text-sm">{m.history.map((h, i) => <li key={i} className="border-t border-shelf/60 py-1.5">{formatDate(h.at)} · {ACTION[h.action] ?? h.action}{h.details.controle ? ` (${h.details.controle})` : ""} · {h.by}{h.details.note ? <span className="block text-xs text-kelp">{h.details.note}</span> : null}</li>)}</ol>
      </section>
    </>
  );
}

function FromQuery() {
  const id = useSearchParams().get("id");
  const { data, error, loading, reload } = useApi<Mission>(id ? `/missions/${id}` : null);
  if (!id) return <ErrorNote message="Aucune mission indiquée." />;
  if (loading && !data) return <Loading />;
  if (error) return <ErrorNote message={error.message} onRetry={reload} />;
  return data ? <MissionView key={data.id} initial={data} /> : null;
}

export default function MissionPage() {
  return <LoginRequired what="L’Ocean Mission Planner"><Suspense fallback={<Loading />}><FromQuery /></Suspense></LoginRequired>;
}
