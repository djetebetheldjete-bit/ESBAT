"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import CameraPlayer, { type Camera } from "@/components/CameraPlayer";
import LoginRequired from "@/components/LoginRequired";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import { api, ApiError, fetchBlob, formatDate } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

interface Live {
  vehicle: { id: string; name: string; status: string; max_depth_m: number | null; cameras: Camera[]; has_key: boolean; arms: number; tethered: boolean };
  link: "connecte" | "intermittent" | "silencieux" | "jamais"; last_seen_at: string | null; server_time: string;
  telemetry: { recorded_at: string; depth_m: number | null; lat: number | null; lon: number | null; position_source: string; position_uncertainty_m: number | null; heading_deg: number | null; battery_pct: number | null; temperature_c: number | null; salinity_psu: number | null; state: string | null } | null;
  mission: { id: string; ref: string; title: string; waypoints: number } | null;
  pending_commands: number;
}
interface CatalogueItem { kind: string; safety_class: string; label: string; params: Record<string, { type: string; min: number; max: number }> }
interface Cmd { id: string; ref: string; label: string; safety_class: string; params: Record<string, number>; status: string; status_label: string; requested_by: string; requested_by_id: string | null; authorized_by: string | null; created_at: string; vehicle_response: string | null }
interface Media { id: string; file_id: string; name: string; kind: string; sha256: string; camera_key: string | null; recorded_at: string; depth_m: number | null; lat: number | null; lon: number | null; position_source: string; position_uncertainty_m: number | null; note: string | null }

const LINK = { connecte: { label: "Liaison active", tone: "ok" }, intermittent: { label: "Liaison intermittente", tone: "wait" }, silencieux: { label: "Aucun message depuis plus de 10 min", tone: "fail" }, jamais: { label: "Jamais connecté", tone: "muted" } } as const;
const CLASS: Record<string, { label: string; help: string }> = {
  information: { label: "Information", help: "Sans effet sur le véhicule." },
  capteur: { label: "Caméras et éclairage", help: "Autorisées par le chercheur qui les demande, pendant une mission en cours." },
  navigation: { label: "Navigation", help: "Autorisées par le chercheur qui les demande, pendant une mission en cours." },
  actionneur: { label: "Prélèvement et bras", help: "Une seconde personne doit autoriser. Le véhicule peut toujours refuser." },
};
const POS: Record<string, string> = { gnss_surface: "GNSS en surface", usbl: "USBL", lbl: "LBL", inertielle_dvl: "inertielle et DVL", estime: "estime", aucune: "aucune" };
const fr = (n: number | null | undefined, d = 1) => (n == null ? "—" : n.toLocaleString("fr-FR", { maximumFractionDigits: d }));

function Instrument({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div className="border-t border-shelf/70 py-2">
      <dt className="text-xs text-kelp">{label}</dt>
      <dd className="font-display text-2xl tabular-nums">{value}{value !== "—" && unit ? <span className="ml-1 text-sm text-kelp">{unit}</span> : null}</dd>
    </div>
  );
}

function CommandItem({ c, vehicleId, cameras, arms, onSent }: { c: CatalogueItem; vehicleId: string; cameras: Camera[]; arms: number; onSent: () => void }) {
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function send(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const params = Object.fromEntries(Object.keys(c.params).map((p) => [p, Number(String(f.get(p)).replace(",", "."))]));
    setErr(null);
    try { await api("/deep/commands", { method: "POST", body: JSON.stringify({ vehicle_id: vehicleId, kind: c.kind, params, reason: f.get("reason") }) }); setOpen(false); onSent(); }
    catch (e2) { setErr((e2 as ApiError).message); }
  }
  if (!open) return <button className="btn btn-quiet w-full justify-start py-1.5 text-left text-sm font-normal" onClick={() => setOpen(true)}>{c.label}</button>;
  return (
    <form onSubmit={send} className="space-y-2 rounded-md border border-shelf p-3 text-sm">
      <p className="font-medium">{c.label}</p>
      {Object.entries(c.params).map(([p, s]) => p === "bras" ? (
        <label key={p} className="block"><span className="mb-1 block text-xs text-kelp">Bras</span>
          <select name={p} className="field">{Array.from({ length: arms }, (_, i) => <option key={i} value={i + 1}>Bras {i + 1}</option>)}</select></label>
      ) : p === "camera" ? (
        <label key={p} className="block"><span className="mb-1 block text-xs text-kelp">Caméra</span>
          <select name={p} className="field">{cameras.map((cam, i) => <option key={cam.key} value={i + 1}>{cam.label}</option>)}</select></label>
      ) : (
        <label key={p} className="block"><span className="mb-1 block text-xs text-kelp">{p.replace("_", " ")} ({s.min} à {s.max})</span><input name={p} required inputMode="decimal" className="field" /></label>
      ))}
      <label className="block"><span className="mb-1 block text-xs text-kelp">Motif</span><textarea name="reason" required minLength={10} rows={2} className="field" /></label>
      <div className="flex gap-2"><button className="btn btn-primary py-1.5">{c.safety_class === "actionneur" ? "Demander" : "Envoyer"}</button><button type="button" className="btn btn-quiet py-1.5" onClick={() => setOpen(false)}>Retour</button></div>
      {err && <p className="text-xs text-alert">{err}</p>}
    </form>
  );
}

function Thumb({ m }: { m: Media }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let u: string | null = null;
    if (m.kind === "image") fetchBlob(`/files/${m.file_id}/download`).then((b) => { u = URL.createObjectURL(b); setUrl(u); }).catch(() => {});
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [m.file_id, m.kind]);
  if (m.kind !== "image") return <div className="grid aspect-video place-items-center bg-deep text-xs text-kelp">Vidéo</div>;
  // eslint-disable-next-line @next/next/no-img-element
  return url ? <img src={url} alt={`Image transmise le ${formatDate(m.recorded_at)}`} className="aspect-video w-full object-cover" /> : <div className="aspect-video bg-deep" />;
}

function Console({ vid }: { vid: string }) {
  const { user } = useAuth();
  const router = useRouter();
  const live = useApi<Live>(`/deep/vehicles/${vid}/live`);
  const cat = useApi<CatalogueItem[]>("/deep/commands/catalogue");
  const cmds = useApi<Cmd[]>(`/deep/commands?vehicle_id=${vid}`);
  const media = useApi<Media[]>(`/deep/media?vehicle_id=${vid}&limit=24`);
  const [watch, setWatch] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const operator = user && ["admin", "chercheur"].includes(user.role);
  const { reload: reloadLive } = live;
  const { reload: reloadCmds } = cmds;
  const { reload: reloadMedia } = media;

  useEffect(() => {
    const id = setInterval(() => { reloadLive(); reloadCmds(); }, 5000);
    const id2 = setInterval(reloadMedia, 30000);
    return () => { clearInterval(id); clearInterval(id2); };
  }, [reloadLive, reloadCmds, reloadMedia]);

  if (!live.data) return live.error ? <ErrorNote message={live.error.message} onRetry={live.reload} /> : <Loading />;
  const L = live.data;
  const t = L.telemetry;
  const linkInfo = LINK[L.link];

  async function authorize(c: Cmd, what: "authorize" | "cancel") {
    setErr(null);
    try { await api(`/deep/commands/${c.id}/${what}`, { method: "POST" }); cmds.reload(); live.reload(); } catch (e) { setErr((e as ApiError).message); }
  }
  async function toObservation(m: Media) {
    setErr(null);
    try {
      const o = await api<{ id: string }>("/observations", { method: "POST", body: JSON.stringify({ title: `${L.vehicle.name}, ${m.camera_key ?? "caméra"}, ${formatDate(m.recorded_at)}`, observed_on: m.recorded_at.slice(0, 10), latitude: m.lat, longitude: m.lon, depth_m: m.depth_m, file_ids: [m.file_id], description: `Média transmis par ${L.vehicle.name} (position : ${POS[m.position_source]}${m.position_uncertainty_m ? `, ± ${m.position_uncertainty_m} m` : ""}).` }) });
      router.push(`/multisense/observation?id=${o.id}`);
    } catch (e) { setErr((e as ApiError).message); }
  }

  const pending = (cmds.data ?? []).filter((c) => ["en_attente_autorisation", "autorisee", "transmise"].includes(c.status));
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center gap-3 text-sm">
        <span className="font-display text-xl">{L.vehicle.name}</span>
        <StatusPill tone={linkInfo.tone}>{linkInfo.label}</StatusPill>
        <span className="text-kelp">Dernier contact : {L.last_seen_at ? formatDate(L.last_seen_at) : "jamais"}</span>
        {L.mission ? <Link href={`/missions/mission?id=${L.mission.id}`} className="text-lagoon underline underline-offset-2">{L.mission.ref} en cours</Link> : <span className="text-kelp">Aucune mission en cours</span>}
        <Link href={`/deep/sante?id=${vid}`} className="btn btn-quiet ml-auto py-1.5">Santé du véhicule</Link>
        <button className="btn btn-quiet py-1.5" onClick={() => setWatch((w) => !w)}>{watch ? "Mettre les flux en pause" : "Reprendre les flux"}</button>
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <section aria-label="Caméras">
          {L.vehicle.cameras.length === 0 ? (
            <div className="grid aspect-video place-items-center rounded-md border border-dashed border-shelf p-6 text-center text-sm text-kelp">
              Aucune caméra déclarée pour ce véhicule. Un administrateur les déclare dans la configuration, avec l’adresse de leur flux.
            </div>
          ) : (
            <div className={`grid gap-4 ${L.vehicle.cameras.length > 1 ? "md:grid-cols-2" : ""}`}>
              {L.vehicle.cameras.map((c) => <CameraPlayer key={c.key} cam={c} active={watch} />)}
            </div>
          )}
          <p className="mt-3 text-xs text-kelp">{L.vehicle.tethered ? "Véhicule déclaré relié par câble : la vidéo en direct dépend du flux publié par la station de surface. " : ""}Vidéo en direct seulement si le véhicule est relié par câble (mode ROV) ou en surface : sous l’eau, la liaison acoustique ne porte que quelques kilobits par seconde. En plongée autonome, les images arrivent dans « Médias reçus » quand la liaison le permet ou après la remontée.</p>
        </section>

        <aside className="space-y-8">
          <section aria-label="Instruments">
            <h2 className="font-display text-lg">Instruments</h2>
            {!t ? <p className="mt-2 text-sm text-kelp">Aucun message reçu : rien à afficher.</p> : (
              <>
                <p className="text-xs text-kelp">Message du {formatDate(t.recorded_at)} (horloge du véhicule)</p>
                <dl className="mt-2 grid grid-cols-2 gap-x-4">
                  <Instrument label="Profondeur" value={fr(t.depth_m)} unit="m" />
                  <Instrument label="Cap" value={fr(t.heading_deg, 0)} unit="°" />
                  <Instrument label="Batterie" value={fr(t.battery_pct, 0)} unit="%" />
                  <Instrument label="Température" value={fr(t.temperature_c, 2)} unit="°C" />
                  <Instrument label="Salinité" value={fr(t.salinity_psu, 2)} unit="PSU" />
                  <Instrument label="État" value={t.state ?? "—"} />
                </dl>
                <p className="mt-2 border-t border-shelf/70 pt-2 text-sm">{t.lat != null ? <>Position {fr(t.lat, 5)}, {fr(t.lon, 5)}<span className="block text-xs text-kelp">source : {POS[t.position_source]}{t.position_uncertainty_m != null ? `, ± ${fr(t.position_uncertainty_m)} m` : ""}</span></> : <span className="text-kelp">Position non transmise.</span>}</p>
              </>
            )}
          </section>

          <section aria-label="Fonctions">
            <h2 className="font-display text-lg">Fonctions</h2>
            {!operator ? <p className="mt-2 text-sm text-kelp">Les commandes sont réservées aux chercheurs et aux administrateurs.</p>
              : !L.vehicle.has_key || !["essais", "operationnel"].includes(L.vehicle.status) ? <p className="mt-2 text-sm text-kelp">Ce véhicule ne peut pas recevoir de commandes (statut « {L.vehicle.status} » ou clé de passerelle absente).</p>
              : Object.entries(CLASS).map(([k, info]) => {
                const items = (cat.data ?? []).filter((c) => c.safety_class === k && (c.params.camera === undefined || L.vehicle.cameras.length > 0) && (c.params.bras === undefined || L.vehicle.arms > 0));
                const blocked = k !== "information" && !L.mission;
                return (
                  <div key={k} className="mt-4">
                    <p className="text-sm">{info.label}</p>
                    <p className="text-xs text-kelp">{blocked ? "Disponible pendant une mission en cours." : info.help}</p>
                    {!blocked && <div className="mt-2 space-y-1.5">{items.map((c) => <CommandItem key={c.kind} c={c} vehicleId={vid} cameras={L.vehicle.cameras} arms={L.vehicle.arms} onSent={() => { cmds.reload(); live.reload(); }} />)}</div>}
                  </div>
                );
              })}
          </section>
        </aside>
      </div>

      <section className="mt-10">
        <h2 className="font-display text-xl">Commandes en cours</h2>
        {pending.length === 0 ? <p className="text-sm text-kelp">Aucune.</p> : (
          <ul className="mt-2 text-sm">{pending.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-shelf/70 py-2">
              <span><span className="text-kelp">{c.ref}</span> {c.label} {Object.keys(c.params).length > 0 && <span className="text-kelp">({Object.entries(c.params).map(([k, v]) => `${k} ${v}`).join(", ")})</span>}<span className="block text-xs text-kelp">{c.status_label} · demandée par {c.requested_by}{c.authorized_by ? `, autorisée par ${c.authorized_by}` : ""}</span></span>
              {operator && <span className="flex gap-2">
                {c.status === "en_attente_autorisation" && c.requested_by_id !== user?.id && <button className="btn btn-primary py-1.5" onClick={() => authorize(c, "authorize")}>Autoriser</button>}
                {["en_attente_autorisation", "autorisee"].includes(c.status) && <button className="btn btn-quiet py-1.5" onClick={() => authorize(c, "cancel")}>Annuler</button>}
              </span>}
            </li>))}</ul>
        )}
        <Link href="/deep" className="mt-2 inline-block text-sm text-lagoon underline underline-offset-2">Historique complet des commandes</Link>
      </section>

      <section className="mt-10">
        <h2 className="font-display text-xl">Médias reçus</h2>
        <p className="text-sm text-kelp">Images et vidéos transmises par le véhicule, conservées comme fichiers originaux. Une image peut devenir une observation Multi-Sense.</p>
        {media.data?.length === 0 && <p className="mt-3 text-sm text-kelp">Aucun média reçu.</p>}
        <ul className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{media.data?.map((m) => (
          <li key={m.id} className="overflow-hidden rounded-md border border-shelf text-xs">
            <Thumb m={m} />
            <div className="space-y-1 p-2">
              <p>{formatDate(m.recorded_at)}{m.camera_key ? ` · ${m.camera_key}` : ""}</p>
              <p className="text-kelp">{m.depth_m != null ? `${fr(m.depth_m)} m` : "profondeur inconnue"}{m.lat != null ? ` · ${fr(m.lat, 4)}, ${fr(m.lon, 4)} (${POS[m.position_source]})` : ""}</p>
              <p className="break-all text-[10px] text-kelp">sha256 {m.sha256.slice(0, 16)}…</p>
              {user?.role !== "visiteur" && m.kind === "image" && <button className="text-lagoon underline underline-offset-2" onClick={() => toObservation(m)}>Créer une observation</button>}
            </div>
          </li>))}</ul>
      </section>
      {err && <div className="mt-4"><ErrorNote message={err} /></div>}
      {user?.role === "admin" && <CameraConfig vid={vid} cameras={L.vehicle.cameras} onSaved={live.reload} />}
    </>
  );
}

function CameraConfig({ vid, cameras, onSaved }: { vid: string; cameras: Camera[]; onSaved: () => void }) {
  const [rows, setRows] = useState<Camera[]>(cameras);
  const [err, setErr] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState(false);
  const set = (i: number, k: keyof Camera, v: string) => setRows((r) => r.map((c, j) => (j === i ? { ...c, [k]: v || null } : c)));
  async function save() {
    setErr(null);
    setSaved(false);
    try { await api(`/deep/vehicles/${vid}/cameras`, { method: "PUT", body: JSON.stringify({ cameras: rows.map((c) => ({ ...c, protocol: c.protocol || "aucun" })) }) }); setSaved(true); onSaved(); }
    catch (e) { setErr(e as ApiError); }
  }
  return (
    <details className="mt-12 text-sm">
      <summary className="cursor-pointer text-lagoon">Déclarer les caméras du véhicule (administrateur)</summary>
      <p className="mt-2 max-w-3xl text-kelp">Adresse https du flux fourni par le navire ou la station de surface : HLS (.m3u8), MJPEG, ou WebRTC WHEP. L’ordre des caméras donne leur numéro dans les commandes.</p>
      <div className="mt-3 space-y-2">{rows.map((c, i) => (
        <div key={i} className="grid gap-2 rounded-md border border-shelf p-2 md:grid-cols-[8rem_1fr_8rem_7rem_2fr_auto]">
          <input className="field" placeholder="identifiant" value={c.key} onChange={(e) => set(i, "key", e.target.value)} aria-label="Identifiant" />
          <input className="field" placeholder="Nom" value={c.label} onChange={(e) => set(i, "label", e.target.value)} aria-label="Nom" />
          <input className="field" placeholder="Position" value={c.position ?? ""} onChange={(e) => set(i, "position", e.target.value)} aria-label="Position" />
          <select className="field" value={c.protocol} onChange={(e) => set(i, "protocol", e.target.value)} aria-label="Protocole">{["aucun", "hls", "mjpeg", "whep"].map((p) => <option key={p}>{p}</option>)}</select>
          <input className="field" placeholder="https://…" value={c.url ?? ""} onChange={(e) => set(i, "url", e.target.value)} aria-label="Adresse du flux" />
          <button className="btn btn-quiet py-1.5" onClick={() => setRows((r) => r.filter((_, j) => j !== i))}>Retirer</button>
        </div>))}</div>
      <div className="mt-3 flex gap-2">
        <button className="btn btn-quiet" disabled={rows.length >= 8} onClick={() => setRows((r) => [...r, { key: "", label: "", position: null, protocol: "aucun", url: null, notes: null }])}>Ajouter une caméra</button>
        <button className="btn btn-primary" onClick={save}>Enregistrer</button>
        {saved && <span className="self-center text-lagoon">Enregistré.</span>}
      </div>
      {err && <div role="alert" className="mt-2 text-alert">{err.message}{err.problems.length > 0 && <ul className="list-disc pl-5">{err.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>}
    </details>
  );
}

function Picker() {
  const id = useSearchParams().get("id");
  const router = useRouter();
  const { user } = useAuth();
  const member = user?.role !== "visiteur";
  const vehicles = useApi<{ id: string; name: string; status: string }[]>(member ? "/deep/vehicles" : null);
  if (!member) return <p className="text-sm text-kelp">Le poste de pilotage est réservé aux membres.</p>;
  if (!vehicles.data) return vehicles.error ? <ErrorNote message={vehicles.error.message} /> : <Loading />;
  if (vehicles.data.length === 0) return (
    <div className="rounded-md border border-dashed border-shelf px-5 py-10 text-sm">
      <p>Aucun véhicule enregistré : il n’y a rien à afficher, et rien n’est simulé.</p>
      <p className="mt-2 text-kelp">Quand le prototype TAXONOMIA DEEP (ou un véhicule partenaire) sera prêt : un administrateur l’enregistre dans <Link href="/deep" className="text-lagoon underline underline-offset-2">TAXONOMIA DEEP</Link>, crée sa clé de passerelle et déclare ses caméras. Ce poste affichera alors ses flux, ses instruments et ses fonctions.</p>
    </div>
  );
  const current = id ?? vehicles.data[0].id;
  return (
    <>
      {vehicles.data.length > 1 && (
        <label className="mb-4 block text-sm"><span className="mb-1 block text-kelp">Véhicule</span>
          <select className="field w-72" value={current} onChange={(e) => router.replace(`/deep/console?id=${e.target.value}`)}>{vehicles.data.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
      )}
      <Console key={current} vid={current} />
    </>
  );
}

export default function ConsolePage() {
  return (
    <>
      <PageTitle title="Poste de pilotage" intro="Caméras, instruments et fonctions d’un véhicule réel relié à la passerelle. Chaque valeur affichée a été transmise par le véhicule ; sans message, rien n’est affiché." />
      <LoginRequired what="Le poste de pilotage"><Suspense fallback={<Loading />}><Picker /></Suspense></LoginRequired>
    </>
  );
}
