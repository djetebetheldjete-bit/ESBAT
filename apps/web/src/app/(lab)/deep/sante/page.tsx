"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import LoginRequired from "@/components/LoginRequired";
import NoteAction from "@/components/NoteAction";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";
import VehiclePicker from "@/components/VehiclePicker";
import { api, ApiError, formatDate } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

type Level = "ok" | "attention" | "alarme" | "defaut" | null;
interface Limits { warn_low: number | null; warn_high: number | null; alarm_low: number | null; alarm_high: number | null; justification: string }
interface Measurement { name: string; value: number | null; unit: string | null; text: string | null; level: Level; reason: string; stale: boolean; recorded_at: string; series: [string, number][]; limits: Limits | null }
interface Health {
  vehicle: { id: string; name: string; status: string }; last_report_at: string | null; stale: boolean; overall: Level;
  subsystems: { key: string; label: string; level: Level; measurements: Measurement[] }[];
  missing_subsystems: string[];
  alerts: { id: string; subsystem: string; name: string; level: string; previous_level: string | null; value: number | null; reason: string; at: string; ack: { by: string; at: string; note: string } | null }[];
}

const LEVEL: Record<string, { label: string; cls: string; dot: string }> = {
  ok: { label: "Normal", cls: "text-lagoon border-lagoon/50", dot: "bg-lagoon" },
  attention: { label: "Attention", cls: "text-n-prevision border-n-prevision/60", dot: "bg-n-prevision" },
  alarme: { label: "Alarme", cls: "text-alert border-alert/60", dot: "bg-alert" },
  defaut: { label: "Défaut", cls: "text-alert border-alert", dot: "bg-alert" },
  none: { label: "Non évalué", cls: "text-kelp border-shelf", dot: "bg-shelf" },
};
const SUBSYSTEMS = [["energie", "Énergie"], ["propulsion", "Propulsion"], ["etancheite", "Étanchéité"], ["navigation", "Navigation"], ["communications", "Communications"], ["securite", "Sécurité indépendante"], ["capteurs", "Capteurs et caméras"], ["prelevement", "Prélèvement"], ["calculateur", "Calculateur"], ["autre", "Autre"]];
const fr = (n: number | null) => (n == null ? "—" : n.toLocaleString("fr-FR", { maximumFractionDigits: 3 }));

function Pill({ level }: { level: Level | string }) {
  const l = LEVEL[level ?? "none"];
  return <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs ${l.cls}`}><span className={`h-1.5 w-1.5 rounded-full ${l.dot}`} />{l.label}</span>;
}

/** Courbe des dernières valeurs reçues, avec les seuils s'ils existent. */
function Spark({ series, limits }: { series: [string, number][]; limits: Limits | null }) {
  if (series.length < 2) return null;
  const W = 160, H = 36;
  const vals = series.map((s) => s[1]);
  const marks = limits ? [limits.alarm_low, limits.warn_low, limits.warn_high, limits.alarm_high].filter((x): x is number => x != null) : [];
  const lo = Math.min(...vals, ...marks), hi = Math.max(...vals, ...marks);
  const y = (v: number) => (hi === lo ? H / 2 : H - 3 - ((v - lo) / (hi - lo)) * (H - 6));
  const pts = vals.map((v, i) => `${(i / (vals.length - 1)) * W},${y(v)}`).join(" ");
  return (
    <svg width={W} height={H} className="shrink-0" role="img" aria-label={`Évolution sur ${vals.length} rapports`}>
      {marks.map((m, i) => <line key={i} x1={0} x2={W} y1={y(m)} y2={y(m)} stroke={m === limits?.alarm_low || m === limits?.alarm_high ? "var(--color-alert)" : "var(--color-n-prevision)"} strokeOpacity={0.5} strokeDasharray="3 3" />)}
      <polyline points={pts} fill="none" stroke="var(--color-lagoon)" strokeWidth={1.5} />
    </svg>
  );
}

function LimitForm({ vid, onSaved }: { vid: string; onSaved: () => void }) {
  const [err, setErr] = useState<ApiError | null>(null);
  const [ok, setOk] = useState(false);
  const num = (v: FormDataEntryValue | null) => (v === null || String(v).trim() === "" ? null : Number(String(v).replace(",", ".")));
  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setErr(null); setOk(false);
    try {
      await api(`/deep/vehicles/${vid}/health/limits`, { method: "PUT", body: JSON.stringify({ subsystem: f.get("subsystem"), name: f.get("name"), unit: f.get("unit") || null, warn_low: num(f.get("warn_low")), warn_high: num(f.get("warn_high")), alarm_low: num(f.get("alarm_low")), alarm_high: num(f.get("alarm_high")), justification: f.get("justification") }) });
      setOk(true); onSaved();
    } catch (e2) { setErr(e2 as ApiError); }
  }
  return (
    <details className="mt-12 text-sm">
      <summary className="cursor-pointer text-lagoon">Fixer des seuils (administrateur)</summary>
      <p className="mt-2 max-w-3xl text-kelp">Le nom doit être exactement celui que transmet le véhicule. Chaque seuil vient d’une source citée (fiche technique, essai) : la plateforme n’en propose aucun.</p>
      <form onSubmit={save} className="mt-3 grid max-w-4xl gap-3 sm:grid-cols-4">
        <label><span className="mb-1 block text-kelp">Sous-système</span><select name="subsystem" className="field">{SUBSYSTEMS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        <label className="sm:col-span-2"><span className="mb-1 block text-kelp">Mesure</span><input name="name" required className="field" placeholder="tension batterie" /></label>
        <label><span className="mb-1 block text-kelp">Unité</span><input name="unit" className="field" /></label>
        <label><span className="mb-1 block text-kelp">Alarme sous</span><input name="alarm_low" inputMode="decimal" className="field" /></label>
        <label><span className="mb-1 block text-kelp">Attention sous</span><input name="warn_low" inputMode="decimal" className="field" /></label>
        <label><span className="mb-1 block text-kelp">Attention au-dessus de</span><input name="warn_high" inputMode="decimal" className="field" /></label>
        <label><span className="mb-1 block text-kelp">Alarme au-dessus de</span><input name="alarm_high" inputMode="decimal" className="field" /></label>
        <label className="sm:col-span-4"><span className="mb-1 block text-kelp">Justification (source des seuils)</span><input name="justification" required minLength={10} className="field" /></label>
        <div className="sm:col-span-4 flex items-center gap-3"><button className="btn btn-primary">Enregistrer les seuils</button>{ok && <span className="text-lagoon">Enregistré.</span>}</div>
      </form>
      {err && <div role="alert" className="mt-2 text-alert">{err.message}{err.problems.length > 0 && <ul className="list-disc pl-5">{err.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>}
    </details>
  );
}

function HealthView({ vid }: { vid: string }) {
  const { user } = useAuth();
  const h = useApi<Health>(`/deep/vehicles/${vid}/health?history=60`);
  const [err, setErr] = useState<string | null>(null);
  const { reload } = h;
  useEffect(() => { const id = setInterval(reload, 10000); return () => clearInterval(id); }, [reload]);
  if (!h.data) return h.error ? <ErrorNote message={h.error.message} onRetry={h.reload} /> : <Loading />;
  const d = h.data;
  const operator = user && ["admin", "chercheur"].includes(user.role);
  const open = d.alerts.filter((a) => !a.ack && a.level !== "ok");
  return (
    <>
      <section className={`flex flex-wrap items-center gap-4 rounded-md border p-4 ${d.overall === "alarme" || d.overall === "defaut" ? "border-alert/60 bg-alert/5" : d.overall === "attention" ? "border-n-prevision/50" : "border-shelf"}`}>
        <span className="font-display text-xl">{d.vehicle.name}</span>
        <Pill level={d.overall} />
        <span className="text-sm text-kelp">{d.last_report_at ? `Dernier rapport : ${formatDate(d.last_report_at)}` : "Aucun rapport de santé reçu"}</span>
        {d.stale && <span className="text-sm text-n-prevision">Rapport de plus de 10 minutes : l’état affiché peut ne plus être actuel.</span>}
        {open.length > 0 && <span className="text-sm text-alert">{open.length} alerte(s) à prendre en compte</span>}
        <Link href={`/deep/console?id=${vid}`} className="btn btn-quiet ml-auto py-1.5">Poste de pilotage</Link>
      </section>

      {d.subsystems.length === 0 ? <p className="mt-6 text-sm text-kelp">Le véhicule n’a encore transmis aucune mesure de santé.</p> : (
        <div className="mt-6 grid gap-4 lg:grid-cols-2">
          {d.subsystems.map((s) => (
            <section key={s.key} className="rounded-md border border-shelf p-4">
              <div className="flex items-center justify-between"><h2 className="font-display text-lg">{s.label}</h2><Pill level={s.level} /></div>
              <ul className="mt-2">{s.measurements.map((m) => (
                <li key={m.name} className="flex items-center justify-between gap-3 border-t border-shelf/60 py-2 text-sm">
                  <span className="min-w-0">
                    <span className="block">{m.name}</span>
                    <span className="block text-xs text-kelp">{m.reason}{m.stale ? " · ancienne" : ""}{m.text ? ` · ${m.text}` : ""}</span>
                    {m.limits && <span className="block text-[11px] text-kelp" title={m.limits.justification}>Seuils : {[m.limits.alarm_low != null && `alarme < ${fr(m.limits.alarm_low)}`, m.limits.warn_low != null && `attention < ${fr(m.limits.warn_low)}`, m.limits.warn_high != null && `attention > ${fr(m.limits.warn_high)}`, m.limits.alarm_high != null && `alarme > ${fr(m.limits.alarm_high)}`].filter(Boolean).join(", ")}</span>}
                  </span>
                  <Spark series={m.series} limits={m.limits} />
                  <span className="w-24 shrink-0 text-right font-display text-lg tabular-nums">{fr(m.value)}{m.value != null && m.unit ? <span className="ml-1 text-xs text-kelp">{m.unit}</span> : null}</span>
                  <Pill level={m.level} />
                </li>))}</ul>
            </section>
          ))}
        </div>
      )}
      {d.subsystems.length > 0 && d.missing_subsystems.length > 0 && <p className="mt-3 text-xs text-kelp">Sous-systèmes sans aucune mesure transmise : {d.missing_subsystems.join(", ")}.</p>}

      <section className="mt-10">
        <h2 className="font-display text-xl">Alertes</h2>
        <p className="text-xs text-kelp">Chaque changement d’état est conservé ; une alerte est prise en compte par un chercheur ou un administrateur, avec ce qui a été fait.</p>
        {d.alerts.length === 0 ? <p className="mt-2 text-sm text-kelp">Aucune alerte.</p> : (
          <ul className="mt-2 text-sm">{d.alerts.map((a) => (
            <li key={a.id} className="border-t border-shelf/70 py-2.5">
              <div className="flex flex-wrap items-center gap-3"><Pill level={a.level} /><span>{a.subsystem} · {a.name}{a.value != null ? ` : ${fr(a.value)}` : ""}</span><span className="text-xs text-kelp">{formatDate(a.at)}{a.previous_level ? `, avant : ${LEVEL[a.previous_level].label.toLowerCase()}` : ""} · {a.reason}</span></div>
              {a.ack ? <p className="mt-1 text-xs text-kelp">Pris en compte par {a.ack.by}, {formatDate(a.ack.at)} : {a.ack.note}</p>
                : a.level !== "ok" && operator && <div className="mt-2"><NoteAction label="Prendre en compte" prompt="Ce qui a été constaté ou décidé" onConfirm={async (note) => { try { await api(`/deep/health/alerts/${a.id}/ack`, { method: "POST", body: JSON.stringify({ note }) }); h.reload(); return true; } catch (e) { setErr((e as ApiError).message); return false; } }} /></div>}
            </li>))}</ul>
        )}
        {err && <div className="mt-2"><ErrorNote message={err} /></div>}
      </section>
      {user?.role === "admin" && <LimitForm vid={vid} onSaved={h.reload} />}
    </>
  );
}

export default function HealthPage() {
  return (
    <>
      <PageTitle title="Santé du véhicule" intro="L’état de chaque sous-système tel que le véhicule le transmet : énergie, propulsion, étanchéité, navigation, communications, sécurité indépendante, capteurs, prélèvement. Une mesure n’est jugée que par le véhicule lui-même ou par des seuils justifiés ; sinon elle reste « non évaluée »." />
      <LoginRequired what="La santé du véhicule"><Suspense fallback={<Loading />}><VehiclePicker what="La santé du véhicule">{(vid) => <HealthView key={vid} vid={vid} />}</VehiclePicker></Suspense></LoginRequired>
    </>
  );
}
