"use client";

import type { FeatureCollection } from "geojson";
import Link from "next/link";
import { useMemo, useState } from "react";
import LoginRequired from "@/components/LoginRequired";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import WorldMap, { escapeHtml } from "@/components/WorldMap";
import { api, ApiError, formatDate } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

interface Telemetry { id: number; recorded_at: string; received_at: string; depth_m: number | null; lat: number | null; lon: number | null; position_source: string; position_uncertainty_m: number | null; heading_deg: number | null; battery_pct: number | null; temperature_c: number | null; salinity_psu: number | null; state: string | null }
interface Vehicle { id: string; name: string; status: string; max_depth_m: number | null; endurance_h: number | null; arms: number; tethered: boolean; sensors: string[]; navigation: string[]; notes: string | null; has_key: boolean; key_created_at: string | null; last_seen_at: string | null; active_mission: { id: string; ref: string } | null; last_telemetry: Telemetry | null }
interface CatalogueItem { kind: string; safety_class: string; label: string; params: Record<string, { type: string; min: number; max: number }> }
interface Cmd { id: string; ref: string; kind: string; label: string; safety_class: string; params: Record<string, number>; reason: string; status: string; status_label: string; vehicle: string; mission: string | null; requested_by: string; requested_by_id: string | null; authorized_by: string | null; expires_at: string; vehicle_response: string | null; created_at: string }
interface SampleRow { id: string; ref: string; label: string; kind: string; collected_at: string; lat: number | null; lon: number | null; position_source: string; depth_m: number | null; collector: string; mission: { id: string; ref: string } | null; holder: string | null; last_action: string | null; destroyed: boolean }
interface SampleFull extends SampleRow { preservation: string | null; volume_ml: number | null; permit_reference: string | null; notes: string | null; custody: { action: string; holder: string; location: string | null; note: string | null; occurred_at: string; recorded_by: string }[] }

const V_STATUS: Record<string, string> = { en_conception: "En conception", essais: "Essais", operationnel: "Opérationnel", retire: "Retiré" };
const CLASS: Record<string, { label: string; cls: string }> = {
  information: { label: "Information", cls: "text-lagoon" }, capteur: { label: "Capteur", cls: "text-lagoon" }, navigation: { label: "Navigation", cls: "text-n-prevision" }, actionneur: { label: "Actionneur", cls: "text-ocean" },
};
const POS: Record<string, string> = { gnss_surface: "GNSS en surface", usbl: "Acoustique USBL", lbl: "Acoustique LBL", inertielle_dvl: "Inertielle et loch Doppler", estime: "Estime", aucune: "Aucune" };
const KIND: Record<string, string> = { adne_filtre: "Filtre ADN environnemental", eau: "Eau", tissu: "Tissu", specimen: "Spécimen", sediment: "Sédiment" };
const CUSTODY: Record<string, string> = { collecte: "Collecte", transfert: "Transfert", reception_laboratoire: "Réception au laboratoire", sous_echantillon: "Sous-échantillon", analyse: "Analyse", stockage: "Stockage", destruction: "Destruction" };

function Problem({ err }: { err: ApiError | null }) {
  if (!err) return null;
  return <div role="alert" className="mt-3 rounded-md border border-alert/50 bg-alert/5 px-4 py-3 text-sm text-alert">{err.message}{err.problems.length > 0 && <ul className="mt-1 list-disc pl-5">{err.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>;
}
const isoLocal = (v: FormDataEntryValue | null) => (v ? new Date(String(v)).toISOString() : null);
const num = (v: FormDataEntryValue | null) => (v === null || String(v).trim() === "" ? null : Number(String(v).replace(",", ".")));

function Vehicles({ data, reload }: { data: Vehicle[]; reload: () => void }) {
  const { user } = useAuth();
  const admin = user?.role === "admin";
  const [err, setErr] = useState<ApiError | null>(null);
  const [key, setKey] = useState<{ name: string; key: string } | null>(null);
  const [edit, setEdit] = useState<Vehicle | "new" | null>(null);

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const list = (k: string) => String(f.get(k) ?? "").split(",").map((x) => x.trim()).filter(Boolean);
    const body = { name: f.get("name"), status: f.get("status"), max_depth_m: num(f.get("max_depth_m")), endurance_h: num(f.get("endurance_h")), arms: num(f.get("arms")) ?? 0, tethered: f.get("tethered") === "on", sensors: list("sensors"), navigation: list("navigation"), notes: f.get("notes") || null };
    setErr(null);
    try {
      await api(edit === "new" ? "/deep/vehicles" : `/deep/vehicles/${(edit as Vehicle).id}`, { method: edit === "new" ? "POST" : "PUT", body: JSON.stringify(body) });
      setEdit(null);
      reload();
    } catch (e2) { setErr(e2 as ApiError); }
  }
  async function newKey(v: Vehicle) {
    if (v.has_key && !confirm(`Remplacer la clé de ${v.name} ? L’ancienne cessera de fonctionner.`)) return;
    try { setKey({ name: v.name, ...(await api<{ key: string }>(`/deep/vehicles/${v.id}/key`, { method: "POST" })) }); reload(); }
    catch (e2) { setErr(e2 as ApiError); }
  }
  const e = edit && edit !== "new" ? edit : null;
  return (
    <section>
      {data.length === 0 && (
        <div className="rounded-md border border-dashed border-shelf px-5 py-8 text-sm">
          <p>Aucun véhicule enregistré. TAXONOMIA DEEP n’est pas encore construit : il sera inscrit ici, avec ses capacités réellement mesurées, quand il existera.</p>
          <p className="mt-2 text-kelp">Un autre véhicule réel (AUV ou ROV d’un partenaire) peut aussi être enregistré par un administrateur pour utiliser la passerelle.</p>
        </div>
      )}
      <ul className="grid gap-4 md:grid-cols-2">{data.map((v) => (
        <li key={v.id} className="rounded-md border border-shelf p-4 text-sm">
          <div className="flex items-baseline justify-between gap-3"><span className="font-display text-lg">{v.name}</span><StatusPill tone={v.status === "operationnel" ? "ok" : v.status === "retire" ? "muted" : "wait"}>{V_STATUS[v.status]}</StatusPill></div>
          <p className="mt-1 text-kelp">Profondeur certifiée : {v.max_depth_m ? `${v.max_depth_m} m` : "non renseignée"} · autonomie : {v.endurance_h ? `${v.endurance_h} h` : "non renseignée"} · {v.arms} bras · {v.tethered ? "relié par câble (ROV)" : "autonome (AUV)"}</p>
          {v.sensors.length > 0 && <p className="mt-1">Capteurs : {v.sensors.join(", ")}</p>}
          {v.navigation.length > 0 && <p>Navigation : {v.navigation.join(", ")}</p>}
          <p className="mt-2 text-xs text-kelp">Passerelle : {v.has_key ? `clé créée le ${formatDate(v.key_created_at)}` : "pas de clé"} · dernier contact : {v.last_seen_at ? formatDate(v.last_seen_at) : "jamais"}
            {v.active_mission && <> · mission <Link href={`/missions/mission?id=${v.active_mission.id}`} className="underline">{v.active_mission.ref}</Link> en cours</>}</p>
          {v.last_telemetry && <p className="mt-1 text-xs">Dernier message : {v.last_telemetry.depth_m ?? "?"} m, position {POS[v.last_telemetry.position_source]}, batterie {v.last_telemetry.battery_pct ?? "?"} %</p>}
          {admin && <div className="mt-3 flex gap-2"><button className="btn btn-quiet py-1.5" onClick={() => setEdit(v)}>Modifier</button><button className="btn btn-quiet py-1.5" onClick={() => newKey(v)}>{v.has_key ? "Remplacer la clé" : "Créer la clé de passerelle"}</button></div>}
        </li>))}</ul>
      {key && (
        <div className="mt-4 rounded-md border border-ocean/60 bg-ocean/5 p-4 text-sm">
          <p>Clé de passerelle de {key.name}. Copiez-la maintenant dans la configuration du véhicule : elle ne sera plus jamais affichée.</p>
          <code className="mt-2 block break-all rounded bg-abyss p-2 text-xs">{key.key}</code>
          <div className="mt-2 flex gap-2"><button className="btn btn-quiet py-1.5" onClick={() => navigator.clipboard.writeText(key.key)}>Copier</button><button className="btn btn-quiet py-1.5" onClick={() => setKey(null)}>J’ai copié la clé</button></div>
        </div>
      )}
      {admin && !edit && <button className="btn btn-quiet mt-4" onClick={() => setEdit("new")}>Enregistrer un véhicule</button>}
      {admin && edit && (
        <form onSubmit={save} className="mt-4 grid max-w-3xl gap-3 rounded-md border border-shelf p-4 text-sm sm:grid-cols-2">
          <label><span className="mb-1 block text-kelp">Nom</span><input name="name" required minLength={2} className="field" defaultValue={e?.name} /></label>
          <label><span className="mb-1 block text-kelp">Statut</span><select name="status" className="field" defaultValue={e?.status ?? "en_conception"}>{Object.entries(V_STATUS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label><span className="mb-1 block text-kelp">Profondeur certifiée (m), mesurée en essais</span><input name="max_depth_m" inputMode="decimal" className="field" defaultValue={e?.max_depth_m ?? ""} /></label>
          <label><span className="mb-1 block text-kelp">Autonomie (h)</span><input name="endurance_h" inputMode="decimal" className="field" defaultValue={e?.endurance_h ?? ""} /></label>
          <label><span className="mb-1 block text-kelp">Bras robotisés installés</span><input name="arms" inputMode="numeric" className="field" defaultValue={e?.arms ?? 0} /></label>
          <label className="flex items-center gap-2 pt-6"><input type="checkbox" name="tethered" defaultChecked={e?.tethered} /> Relié par câble (mode ROV : vidéo en direct possible)</label>
          <label><span className="mb-1 block text-kelp">Capteurs (séparés par des virgules)</span><input name="sensors" className="field" defaultValue={e?.sensors.join(", ")} /></label>
          <label><span className="mb-1 block text-kelp">Navigation (séparés par des virgules)</span><input name="navigation" className="field" defaultValue={e?.navigation.join(", ")} /></label>
          <label className="sm:col-span-2"><span className="mb-1 block text-kelp">Notes</span><textarea name="notes" rows={2} className="field" defaultValue={e?.notes ?? ""} /></label>
          <div className="flex gap-2 sm:col-span-2"><button className="btn btn-primary">Enregistrer</button><button type="button" className="btn btn-quiet" onClick={() => setEdit(null)}>Annuler</button></div>
        </form>
      )}
      <Problem err={err} />
    </section>
  );
}

function Commands({ vehicles }: { vehicles: Vehicle[] }) {
  const { user } = useAuth();
  const operator = user && ["admin", "chercheur"].includes(user.role);
  const cat = useApi<CatalogueItem[]>("/deep/commands/catalogue");
  const list = useApi<Cmd[]>("/deep/commands");
  const [kind, setKind] = useState("etat");
  const [err, setErr] = useState<ApiError | null>(null);
  const usable = vehicles.filter((v) => v.has_key && ["essais", "operationnel"].includes(v.status));
  const spec = cat.data?.find((c) => c.kind === kind);

  async function send(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const params = Object.fromEntries(Object.keys(spec?.params ?? {}).map((p) => [p, num(f.get(`p_${p}`))]));
    setErr(null);
    try { await api("/deep/commands", { method: "POST", body: JSON.stringify({ vehicle_id: f.get("vehicle"), kind, params, reason: f.get("reason") }) }); form.reset(); list.reload(); }
    catch (e2) { setErr(e2 as ApiError); }
  }
  async function act(c: Cmd, what: "authorize" | "cancel") {
    setErr(null);
    try { await api(`/deep/commands/${c.id}/${what}`, { method: "POST" }); list.reload(); } catch (e2) { setErr(e2 as ApiError); }
  }
  return (
    <section>
      <ul className="max-w-3xl space-y-1 text-sm text-kelp">
        <li>La plateforme dépose les commandes ; le véhicule les relève, peut les refuser, et son système de sécurité indépendant reste maître.</li>
        <li>Caméras, éclairage et navigation : autorisés par le chercheur qui les demande. Actionneurs (prélèvement, bras) : une seconde personne doit autoriser, dans les 15 minutes.</li>
        <li>Hors demande d’information, aucune commande sans mission en cours affectée au véhicule. Une commande non relevée expire.</li>
      </ul>
      {operator && (usable.length === 0 ? <p className="mt-4 text-sm text-kelp">Aucun véhicule en essais ou opérationnel avec une clé de passerelle : aucune commande ne peut être envoyée.</p> : (
        <form onSubmit={send} className="mt-5 grid max-w-3xl gap-3 rounded-md border border-shelf p-4 text-sm sm:grid-cols-2">
          <label><span className="mb-1 block text-kelp">Véhicule</span><select name="vehicle" className="field">{usable.map((v) => <option key={v.id} value={v.id}>{v.name}{v.active_mission ? ` (${v.active_mission.ref})` : ""}</option>)}</select></label>
          <label><span className="mb-1 block text-kelp">Commande</span><select className="field" value={kind} onChange={(e) => setKind(e.target.value)}>{cat.data?.map((c) => <option key={c.kind} value={c.kind}>{CLASS[c.safety_class].label} · {c.label}</option>)}</select></label>
          {spec && Object.entries(spec.params).map(([p, s]) => <label key={p}><span className="mb-1 block text-kelp">{p} ({s.min} à {s.max})</span><input name={`p_${p}`} required inputMode="decimal" className="field" /></label>)}
          <label className="sm:col-span-2"><span className="mb-1 block text-kelp">Motif</span><textarea name="reason" required minLength={10} rows={2} className="field" /></label>
          <div className="sm:col-span-2"><button className="btn btn-primary">{spec?.safety_class === "actionneur" ? "Demander (seconde autorisation requise)" : "Envoyer"}</button></div>
        </form>
      ))}
      <Problem err={err} />
      <div className="mt-6">
        {list.data?.length === 0 && <p className="text-sm text-kelp">Aucune commande.</p>}
        <ul className="text-sm">{list.data?.map((c) => (
          <li key={c.id} className="border-t border-shelf/70 py-3">
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <span><span className="text-kelp">{c.ref}</span> <span className={CLASS[c.safety_class].cls}>{CLASS[c.safety_class].label}</span> · {c.label} {Object.keys(c.params).length > 0 && <span className="text-kelp">({Object.entries(c.params).map(([k, v]) => `${k} ${v}`).join(", ")})</span>}</span>
              <StatusPill tone={["acquittee", "autorisee", "transmise"].includes(c.status) ? "ok" : c.status === "en_attente_autorisation" ? "wait" : c.status === "refusee_par_vehicule" ? "fail" : "muted"}>{c.status_label}</StatusPill>
            </div>
            <p className="text-xs text-kelp">{c.vehicle}{c.mission ? ` · ${c.mission}` : ""} · demandée par {c.requested_by}{c.authorized_by ? `, autorisée par ${c.authorized_by}` : ""} · {formatDate(c.created_at)} · expire {formatDate(c.expires_at)}</p>
            <p className="text-xs">Motif : {c.reason}</p>
            {c.vehicle_response && <p className="text-xs">Réponse du véhicule : {c.vehicle_response}</p>}
            {operator && (
              <div className="mt-2 flex gap-2">
                {c.status === "en_attente_autorisation" && c.requested_by_id !== user?.id && <button className="btn btn-primary py-1.5" onClick={() => act(c, "authorize")}>Autoriser (seconde personne)</button>}
                {["en_attente_autorisation", "autorisee"].includes(c.status) && <button className="btn btn-quiet py-1.5" onClick={() => act(c, "cancel")}>Annuler</button>}
              </div>
            )}
          </li>))}</ul>
      </div>
    </section>
  );
}

function TelemetryView({ vehicles }: { vehicles: Vehicle[] }) {
  const [vid, setVid] = useState(vehicles[0]?.id ?? "");
  const t = useApi<{ items: Telemetry[]; note: string }>(vid ? `/deep/telemetry?vehicle_id=${vid}&limit=500` : null);
  const pts = useMemo<FeatureCollection>(() => ({ type: "FeatureCollection", features: (t.data?.items ?? []).filter((x) => x.lat != null).map((x) => ({ type: "Feature", geometry: { type: "Point", coordinates: [x.lon!, x.lat!] }, properties: { ...x } })) }), [t.data]);
  if (vehicles.length === 0) return <p className="text-sm text-kelp">Aucun véhicule : aucune télémétrie.</p>;
  return (
    <section>
      <label className="text-sm"><span className="mb-1 block text-kelp">Véhicule</span><select className="field w-72" value={vid} onChange={(e) => setVid(e.target.value)}>{vehicles.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
      {t.loading && <Loading />}
      {t.data && t.data.items.length === 0 && <p className="mt-4 text-sm text-kelp">Aucun message reçu de ce véhicule.</p>}
      {t.data && t.data.items.length > 0 && (
        <>
          {pts.features.length > 0 && <div className="mt-4"><WorldMap points={pts} height={320} label="Positions transmises" popup={(p) => `${escapeHtml(p.recorded_at)}<br>${p.depth_m ?? "?"} m · ${escapeHtml(POS[String(p.position_source)])}${p.position_uncertainty_m ? ` ± ${p.position_uncertainty_m} m` : ""}`} /></div>}
          <p className="mt-3 text-xs text-kelp">{t.data.note}</p>
          <div className="mt-2 overflow-x-auto"><table className="w-full text-sm">
            <thead className="text-kelp"><tr>{["Heure du véhicule", "Profondeur", "Position", "Source", "Temp.", "Salinité", "Batterie", "État"].map((h) => <th key={h} className="py-1 pr-3 text-left font-normal">{h}</th>)}</tr></thead>
            <tbody>{t.data.items.map((x) => (
              <tr key={x.id} className="border-t border-shelf/60"><td className="py-1 pr-3">{formatDate(x.recorded_at)}</td><td className="pr-3">{x.depth_m ?? "—"} m</td>
                <td className="pr-3">{x.lat != null ? `${x.lat.toFixed(5)}, ${x.lon!.toFixed(5)}${x.position_uncertainty_m != null ? ` ± ${x.position_uncertainty_m} m` : ""}` : "—"}</td>
                <td className="pr-3">{POS[x.position_source]}</td><td className="pr-3">{x.temperature_c ?? "—"} °C</td><td className="pr-3">{x.salinity_psu ?? "—"}</td><td className="pr-3">{x.battery_pct ?? "—"} %</td><td>{x.state ?? "—"}</td></tr>))}</tbody>
          </table></div>
        </>
      )}
    </section>
  );
}

function SampleDetail({ id, onChange }: { id: string; onChange: () => void }) {
  const s = useApi<SampleFull>(`/deep/samples/${id}`);
  const [err, setErr] = useState<ApiError | null>(null);
  if (!s.data) return <Loading />;
  const d = s.data;
  async function add(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    setErr(null);
    try { await api(`/deep/samples/${id}/custody`, { method: "POST", body: JSON.stringify({ action: f.get("action"), holder: f.get("holder"), location: f.get("location") || null, note: f.get("note") || null, occurred_at: isoLocal(f.get("occurred_at")) }) }); form.reset(); s.reload(); onChange(); }
    catch (e2) { setErr(e2 as ApiError); }
  }
  return (
    <div className="mt-2 rounded-md bg-deep/60 p-3 text-xs">
      <p>{d.preservation ? `Conservation : ${d.preservation}. ` : ""}{d.volume_ml ? `Volume : ${d.volume_ml} ml. ` : ""}{d.permit_reference ? `Autorisation : ${d.permit_reference}. ` : ""}{d.notes}</p>
      <ol className="mt-2">{d.custody.map((c, i) => <li key={i} className="border-t border-shelf/60 py-1">{formatDate(c.occurred_at)} · {CUSTODY[c.action]} · {c.holder}{c.location ? `, ${c.location}` : ""}{c.note ? ` — ${c.note}` : ""} <span className="text-kelp">(saisi par {c.recorded_by})</span></li>)}</ol>
      {!d.destroyed && (
        <form onSubmit={add} className="mt-3 grid gap-2 sm:grid-cols-5">
          <select name="action" className="field">{Object.entries(CUSTODY).filter(([k]) => k !== "collecte").map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <input name="holder" required minLength={2} placeholder="Détenteur après l’opération" className="field" aria-label="Détenteur" />
          <input name="location" placeholder="Lieu" className="field" aria-label="Lieu" />
          <input name="occurred_at" type="datetime-local" required className="field" aria-label="Date et heure" />
          <button className="btn btn-quiet">Ajouter à la chaîne</button>
          <input name="note" placeholder="Note (facultatif)" className="field sm:col-span-5" aria-label="Note" />
        </form>
      )}
      <Problem err={err} />
    </div>
  );
}

function Samples() {
  const list = useApi<SampleRow[]>("/deep/samples");
  const missions = useApi<{ id: string; ref: string; title: string }[]>("/missions");
  const [open, setOpen] = useState<string | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const body = { label: f.get("label"), kind: f.get("kind"), collected_at: isoLocal(f.get("collected_at")), lat: num(f.get("lat")), lon: num(f.get("lon")),
      position_source: f.get("position_source"), depth_m: num(f.get("depth_m")), collector: f.get("collector"), preservation: f.get("preservation") || null,
      volume_ml: num(f.get("volume_ml")), permit_reference: f.get("permit_reference") || null, notes: f.get("notes") || null,
      mission_id: f.get("mission_id") || null, holder: f.get("holder"), location: f.get("location") || null };
    setErr(null);
    try { await api("/deep/samples", { method: "POST", body: JSON.stringify(body) }); form.reset(); list.reload(); } catch (e2) { setErr(e2 as ApiError); }
  }
  return (
    <section>
      <p className="max-w-3xl text-sm text-kelp">Échantillons réellement prélevés, par le véhicule ou lors d’une campagne en mer, avec leur chaîne de conservation : chaque passage de main est ajouté, jamais modifié.</p>
      {list.data?.length === 0 && <p className="mt-4 text-sm text-kelp">Aucun échantillon enregistré.</p>}
      <ul className="mt-4 text-sm">{list.data?.map((s) => (
        <li key={s.id} className="border-t border-shelf/70 py-3">
          <button className="flex w-full flex-wrap items-baseline justify-between gap-3 text-left" onClick={() => setOpen(open === s.id ? null : s.id)} aria-expanded={open === s.id}>
            <span><span className="text-kelp">{s.ref}</span> {s.label} · {KIND[s.kind]}<span className="block text-xs text-kelp">{formatDate(s.collected_at)}{s.depth_m != null ? `, ${s.depth_m} m` : ""}{s.lat != null ? `, ${s.lat.toFixed(4)}, ${s.lon!.toFixed(4)} (${POS[s.position_source]})` : ""} · {s.collector}{s.mission ? ` · ${s.mission.ref}` : ""}</span></span>
            <span className="text-xs">{s.destroyed ? "Détruit" : `Chez ${s.holder}`}</span>
          </button>
          {open === s.id && <SampleDetail id={s.id} onChange={list.reload} />}
        </li>))}</ul>
      <details className="mt-6 text-sm"><summary className="cursor-pointer text-lagoon">Enregistrer un échantillon</summary>
        <form onSubmit={create} className="mt-3 grid max-w-4xl gap-3 sm:grid-cols-3">
          <label><span className="mb-1 block text-kelp">Étiquette physique</span><input name="label" required minLength={2} className="field" /></label>
          <label><span className="mb-1 block text-kelp">Type</span><select name="kind" className="field">{Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label><span className="mb-1 block text-kelp">Collecte (date et heure)</span><input name="collected_at" type="datetime-local" required className="field" /></label>
          <label><span className="mb-1 block text-kelp">Latitude</span><input name="lat" inputMode="decimal" className="field" /></label>
          <label><span className="mb-1 block text-kelp">Longitude</span><input name="lon" inputMode="decimal" className="field" /></label>
          <label><span className="mb-1 block text-kelp">Source de la position</span><select name="position_source" className="field" defaultValue="aucune">{Object.entries(POS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label><span className="mb-1 block text-kelp">Profondeur (m)</span><input name="depth_m" inputMode="decimal" className="field" /></label>
          <label><span className="mb-1 block text-kelp">Collecteur (personne ou véhicule)</span><input name="collector" required minLength={2} className="field" /></label>
          <label><span className="mb-1 block text-kelp">Mission</span><select name="mission_id" className="field"><option value="">Aucune</option>{missions.data?.map((m) => <option key={m.id} value={m.id}>{m.ref} · {m.title}</option>)}</select></label>
          <label><span className="mb-1 block text-kelp">Conservation</span><input name="preservation" className="field" placeholder="éthanol 96 %, −80 °C…" /></label>
          <label><span className="mb-1 block text-kelp">Volume (ml)</span><input name="volume_ml" inputMode="decimal" className="field" /></label>
          <label><span className="mb-1 block text-kelp">Autorisation de prélèvement</span><input name="permit_reference" className="field" /></label>
          <label><span className="mb-1 block text-kelp">Détenteur actuel</span><input name="holder" required minLength={2} className="field" /></label>
          <label><span className="mb-1 block text-kelp">Lieu</span><input name="location" className="field" /></label>
          <label><span className="mb-1 block text-kelp">Notes</span><input name="notes" className="field" /></label>
          <div className="sm:col-span-3"><button className="btn btn-primary">Enregistrer l’échantillon</button></div>
        </form>
      </details>
      <Problem err={err} />
    </section>
  );
}

const TABS = [["vehicules", "Véhicules"], ["commandes", "Commandes"], ["telemetrie", "Télémétrie"], ["echantillons", "Échantillons"], ["protocole", "Protocole de la passerelle"]] as const;

function Deep() {
  const { user } = useAuth();
  const member = user?.role !== "visiteur";
  const vehicles = useApi<Vehicle[]>(member ? "/deep/vehicles" : null);
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("vehicules");
  if (!member) return <p className="text-sm text-kelp">La passerelle et les échantillons sont réservés aux membres.</p>;
  if (vehicles.loading && !vehicles.data) return <Loading />;
  if (vehicles.error) return <ErrorNote message={vehicles.error.message} onRetry={vehicles.reload} />;
  const vs = vehicles.data ?? [];
  return (
    <>
      <div role="tablist" className="mb-6 flex flex-wrap gap-1 border-b border-shelf">
        {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === k ? "border-ocean text-foam" : "border-transparent text-kelp hover:text-foam"}`}>{l}</button>)}
      </div>
      {tab === "vehicules" && <Vehicles data={vs} reload={vehicles.reload} />}
      {tab === "commandes" && <Commands vehicles={vs} />}
      {tab === "telemetrie" && <TelemetryView vehicles={vs} />}
      {tab === "echantillons" && <Samples />}
      {tab === "protocole" && (
        <section className="max-w-3xl space-y-3 text-sm">
          <p>Le logiciel embarqué du véhicule s’authentifie avec sa clé dans l’en-tête <code>X-Vehicle-Key</code>, sur quatre adresses :</p>
          <ul className="list-disc space-y-1 pl-5">
            <li><code>POST /api/deep/gateway/telemetry</code> : jusqu’à 500 messages {"{recorded_at, depth_m, lat, lon, position_source, position_uncertainty_m, heading_deg, battery_pct, temperature_c, salinity_psu, state}"}. Chaque message est validé seul ; la réponse liste les refus et leur raison.</li>
            <li><code>GET /api/deep/gateway/commands</code> : relève les commandes autorisées et non expirées ; chacune n’est remise qu’une fois.</li>
            <li><code>POST /api/deep/gateway/media</code> : image ou vidéo (multipart : file, recorded_at, camera_key, depth_m, lat, lon, position_source, position_uncertainty_m, command_id, note). Conservée comme fichier original sous son empreinte, avec les mêmes règles de position.</li>
            <li><code>POST /api/deep/gateway/commands/&#123;id&#125;/answer</code> : {"{outcome: acquittee | refusee_par_vehicule, response}"}.</li>
          </ul>
          <p>Sources de position admises : GNSS en surface (refusé au-delà d’un mètre de profondeur, le signal ne traversant pas l’eau), USBL, LBL, centrale inertielle et loch Doppler, estime. Toute position en plongée indique son incertitude en mètres. Horodatage avec fuseau, UTC recommandé.</p>
          <p>Vidéo en direct : la station de surface (navire, bouée relais ou câble du mode ROV) publie chaque caméra en HLS, MJPEG ou WebRTC WHEP à une adresse https, que l’administrateur déclare dans le poste de pilotage.</p>
          <p>Sous l’eau, la liaison passe par modem acoustique, à faible débit et avec des coupures : le véhicule doit fonctionner sans la plateforme. Il relève les commandes quand la liaison le permet, peut toutes les refuser, et son système de sécurité indépendant (lest largable, remontée d’urgence, arrêt des actionneurs) ne dépend d’aucune commande.</p>
        </section>
      )}
    </>
  );
}

export default function DeepPage() {
  return (
    <>
      <PageTitle title="TAXONOMIA DEEP" intro="La liaison entre la plateforme et un véhicule sous-marin autonome : télémétrie reçue telle quelle, commandes autorisées par des humains, échantillons suivis jusqu’au laboratoire.">
        <p className="mt-3 flex flex-wrap gap-2">
          <Link href="/deep/console" className="btn btn-primary">Poste de pilotage</Link>
          <Link href="/deep/sante" className="btn btn-quiet">Santé du véhicule</Link>
          <Link href="/deep/prototype" className="btn btn-quiet">Laboratoire du prototype</Link>
        </p>
        <p className="mt-3 text-sm text-n-prevision">Le véhicule TAXONOMIA DEEP n’est pas encore construit : sa construction se suit dans le laboratoire du prototype. Cette page ne montre que des véhicules et des messages réels.</p>
      </PageTitle>
      <LoginRequired what="TAXONOMIA DEEP"><Deep /></LoginRequired>
    </>
  );
}
