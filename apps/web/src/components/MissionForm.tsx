"use client";

import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { ObsSummary, TaxonSummary } from "@/lib/types";

export interface Waypoint { lat: number; lon: number; depth_m: number; action: string; note?: string | null }
export interface MissionInput {
  title: string; objective: string; lat_min: number; lat_max: number; lon_min: number; lon_max: number;
  min_depth_m: number; max_depth_m: number; start_date: string | null; end_date: string | null;
  vehicle_id: string | null; target_taxon_ids: string[]; target_observation_ids: string[]; waypoints: Waypoint[];
}
interface VehicleRow { id: string; name: string; status: string; max_depth_m: number | null }

const ACTIONS = ["transit", "observation", "prelevement"];

/** Points de passage saisis une ligne par point : latitude ; longitude ; profondeur (m) ; action ; note */
function parseWaypoints(text: string): { points: Waypoint[]; errors: string[] } {
  const points: Waypoint[] = [];
  const errors: string[] = [];
  text.split("\n").map((l) => l.trim()).filter(Boolean).forEach((line, i) => {
    const [lat, lon, depth, action = "observation", ...note] = line.split(";").map((x) => x.trim());
    const n = (x: string) => Number(x?.replace(",", "."));
    const p = { lat: n(lat), lon: n(lon), depth_m: n(depth), action, note: note.join(";") || null };
    if ([p.lat, p.lon, p.depth_m].some((x) => !Number.isFinite(x))) errors.push(`ligne ${i + 1} : nombres attendus`);
    else if (!ACTIONS.includes(action)) errors.push(`ligne ${i + 1} : action « ${action} » inconnue`);
    else points.push(p);
  });
  return { points, errors };
}

export const waypointsText = (w: Waypoint[]) =>
  w.map((p) => [p.lat, p.lon, p.depth_m, p.action, p.note ?? ""].join(" ; ").replace(/ ; $/, "")).join("\n");

export default function MissionForm({ initial, onSaved, submitLabel, path, method }: {
  initial?: Partial<MissionInput>; onSaved: (m: { id: string }) => void; submitLabel: string; path: string; method: "POST" | "PUT";
}) {
  const taxa = useApi<{ items: TaxonSummary[] }>("/taxa?page_size=100");
  const obs = useApi<{ items: ObsSummary[] }>("/observations");
  const vehicles = useApi<VehicleRow[]>("/deep/vehicles");
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const i = initial ?? {};

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const wp = parseWaypoints(String(f.get("waypoints") ?? ""));
    if (wp.errors.length) return setErr(new ApiError(422, "Points de passage illisibles", wp.errors));
    const num = (k: string) => Number(String(f.get(k)).replace(",", "."));
    const body: MissionInput = {
      title: String(f.get("title")), objective: String(f.get("objective")),
      lat_min: num("lat_min"), lat_max: num("lat_max"), lon_min: num("lon_min"), lon_max: num("lon_max"),
      min_depth_m: num("min_depth_m"), max_depth_m: num("max_depth_m"),
      start_date: (f.get("start_date") as string) || null, end_date: (f.get("end_date") as string) || null,
      vehicle_id: (f.get("vehicle_id") as string) || null,
      target_taxon_ids: f.getAll("taxa") as string[], target_observation_ids: f.getAll("obs") as string[],
      waypoints: wp.points,
    };
    setBusy(true);
    setErr(null);
    try {
      onSaved(await api<{ id: string }>(path, { method, body: JSON.stringify(body) }));
    } catch (e2) {
      setErr(e2 as ApiError);
    } finally {
      setBusy(false);
    }
  }

  const field = (name: keyof MissionInput, label: string, extra: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label className="block"><span className="mb-1 block text-kelp">{label}</span>
      <input name={name} className="field" defaultValue={(i[name] as string | number | undefined) ?? ""} {...extra} /></label>
  );
  return (
    <form onSubmit={submit} className="grid max-w-4xl gap-5 text-sm">
      {field("title", "Titre", { required: true, minLength: 3, maxLength: 300 })}
      <label className="block"><span className="mb-1 block text-kelp">Objectif scientifique</span>
        <textarea name="objective" required minLength={10} maxLength={5000} rows={3} className="field" defaultValue={i.objective ?? ""} /></label>
      <fieldset className="grid gap-3 sm:grid-cols-4">
        <legend className="mb-1 text-kelp">Zone (degrés décimaux, rectangle)</legend>
        {field("lat_min", "Latitude sud", { required: true, inputMode: "decimal" })}
        {field("lat_max", "Latitude nord", { required: true, inputMode: "decimal" })}
        {field("lon_min", "Longitude ouest", { required: true, inputMode: "decimal" })}
        {field("lon_max", "Longitude est", { required: true, inputMode: "decimal" })}
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-4">
        {field("min_depth_m", "Profondeur min. (m)", { required: true, inputMode: "decimal" })}
        {field("max_depth_m", "Profondeur max. (m)", { required: true, inputMode: "decimal" })}
        {field("start_date", "Début (facultatif)", { type: "date" })}
        {field("end_date", "Fin (facultatif)", { type: "date" })}
      </div>
      <label className="block"><span className="mb-1 block text-kelp">Véhicule</span>
        <select name="vehicle_id" className="field" defaultValue={i.vehicle_id ?? ""}>
          <option value="">Aucun pour l’instant</option>
          {vehicles.data?.map((v) => <option key={v.id} value={v.id}>{v.name} ({v.status}{v.max_depth_m ? `, ${v.max_depth_m} m` : ""})</option>)}
        </select>
        {vehicles.data?.length === 0 && <span className="mt-1 block text-xs text-kelp">Aucun véhicule enregistré : TAXONOMIA DEEP n’est pas encore construit. La mission peut être préparée et approuvée, pas exécutée.</span>}
      </label>
      <div className="grid gap-5 md:grid-cols-2">
        <fieldset><legend className="mb-1 text-kelp">Espèces ciblées</legend>
          <div className="max-h-48 overflow-auto rounded-md border border-shelf p-2">
            {(taxa.data?.items ?? []).length === 0 ? <p className="text-kelp">Catalogue vide.</p> : taxa.data!.items.map((t) => (
              <label key={t.id} className="flex items-center gap-2 py-0.5"><input type="checkbox" name="taxa" value={t.id} defaultChecked={i.target_taxon_ids?.includes(t.id)} /><span className="binomial">{t.scientific_name}</span></label>))}
          </div></fieldset>
        <fieldset><legend className="mb-1 text-kelp">Observations à revoir</legend>
          <div className="max-h-48 overflow-auto rounded-md border border-shelf p-2">
            {(obs.data?.items ?? []).length === 0 ? <p className="text-kelp">Aucune observation.</p> : obs.data!.items.map((o) => (
              <label key={o.id} className="flex items-center gap-2 py-0.5"><input type="checkbox" name="obs" value={o.id} defaultChecked={i.target_observation_ids?.includes(o.id)} />{o.ref} · {o.title}</label>))}
          </div></fieldset>
      </div>
      <label className="block"><span className="mb-1 block text-kelp">Points de passage, un par ligne : latitude ; longitude ; profondeur (m) ; action (transit, observation ou prelevement) ; note</span>
        <textarea name="waypoints" rows={5} className="field font-mono text-xs" defaultValue={i.waypoints ? waypointsText(i.waypoints) : ""} placeholder="5.12 ; -3.95 ; 25 ; observation ; tombant nord" /></label>
      <div><button className="btn btn-primary" disabled={busy}>{busy ? "Enregistrement…" : submitLabel}</button></div>
      {err && <div role="alert" className="rounded-md border border-alert/50 bg-alert/5 px-4 py-3 text-alert">{err.message}{err.problems.length > 0 && <ul className="mt-1 list-disc pl-5">{err.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>}
    </form>
  );
}
