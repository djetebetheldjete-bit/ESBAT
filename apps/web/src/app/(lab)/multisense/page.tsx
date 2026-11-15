"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import LoginRequired from "@/components/LoginRequired";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import { api, ApiError, formatDate } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import type { ObsSummary, TaxonSummary } from "@/lib/types";


const STATUS_TONE: Record<string, "ok" | "wait" | "fail" | "muted"> = { soumise: "muted", analysee: "wait", identifiee: "ok", a_verifier: "fail" };
const num = (v: FormDataEntryValue | null) => (v === null || String(v).trim() === "" ? null : Number(String(v).replace(",", ".")));

function NewObservation() {
  const router = useRouter();
  const taxa = useApi<{ items: TaxonSummary[] }>("/taxa?page_size=100");
  const [traits, setTraits] = useState([{ trait: "", value: "", unit: "" }]);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      const fileIds: string[] = [];
      for (const file of f.getAll("media") as File[]) {
        if (!file.size) continue;
        const fd = new FormData();
        fd.append("file", file);
        fd.append("description", `Média de l’observation « ${f.get("title")} »`);
        fileIds.push((await api<{ id: string }>("/files", { method: "POST", body: fd })).id);
      }
      const body = {
        title: f.get("title"),
        observed_on: f.get("observed_on") || null,
        latitude: num(f.get("latitude")),
        longitude: num(f.get("longitude")),
        depth_m: num(f.get("depth_m")),
        temperature_c: num(f.get("temperature_c")),
        salinity_psu: num(f.get("salinity_psu")),
        habitat: f.get("habitat") || null,
        description: f.get("description") || null,
        morphology: traits.filter((t) => t.trait.trim() && t.value.trim()).map((t) => ({ ...t, unit: t.unit || null })),
        sequence: f.get("sequence") || null,
        file_ids: fileIds,
        proposed_taxon_id: f.get("proposed") || null,
      };
      const o = await api<{ id: string }>("/observations", { method: "POST", body: JSON.stringify(body) });
      router.push(`/multisense/observation?id=${o.id}`);
    } catch (err) {
      setError(err as ApiError);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="mt-6 space-y-6 rounded-md border border-shelf bg-deep/40 p-5 text-sm">
      <h2 className="font-display text-xl">Nouvelle observation</h2>
      <p className="max-w-2xl text-kelp">Saisissez seulement ce qui a été réellement observé ou mesuré. Un champ vide reste vide : rien n’est complété automatiquement.</p>
      <div className="grid gap-4 md:grid-cols-3">
        <label className="md:col-span-2"><span className="mb-1 block text-kelp">Titre</span><input name="title" required minLength={3} maxLength={300} className="field" placeholder="ex. Ophiure, plongée ROV 12, talus continental" /></label>
        <label><span className="mb-1 block text-kelp">Date d’observation</span><input name="observed_on" type="date" className="field" /></label>
        <label><span className="mb-1 block text-kelp">Latitude (°)</span><input name="latitude" inputMode="decimal" className="field" /></label>
        <label><span className="mb-1 block text-kelp">Longitude (°)</span><input name="longitude" inputMode="decimal" className="field" /></label>
        <label><span className="mb-1 block text-kelp">Profondeur (m)</span><input name="depth_m" inputMode="decimal" className="field" /></label>
        <label><span className="mb-1 block text-kelp">Température (°C)</span><input name="temperature_c" inputMode="decimal" className="field" /></label>
        <label><span className="mb-1 block text-kelp">Salinité (PSU)</span><input name="salinity_psu" inputMode="decimal" className="field" /></label>
        <label>
          <span className="mb-1 block text-kelp">Nom proposé (catalogue)</span>
          <select name="proposed" className="field" defaultValue="">
            <option value="">Aucun</option>
            {taxa.data?.items.map((t) => <option key={t.id} value={t.id}>{t.scientific_name}</option>)}
          </select>
        </label>
      </div>
      <label className="block"><span className="mb-1 block text-kelp">Habitat</span><input name="habitat" maxLength={2000} className="field" placeholder="substrat, communauté, conditions" /></label>
      <label className="block"><span className="mb-1 block text-kelp">Description</span><textarea name="description" maxLength={5000} rows={3} className="field" /></label>
      <fieldset>
        <legend className="mb-1 text-kelp">Mesures morphologiques</legend>
        {traits.map((t, i) => (
          <div key={i} className="mb-2 grid grid-cols-[2fr_1fr_1fr] gap-2">
            <input aria-label="Caractère" className="field" placeholder="caractère, ex. longueur totale" value={t.trait} onChange={(e) => setTraits(traits.map((x, j) => (j === i ? { ...x, trait: e.target.value } : x)))} />
            <input aria-label="Valeur" className="field" placeholder="valeur" value={t.value} onChange={(e) => setTraits(traits.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))} />
            <input aria-label="Unité" className="field" placeholder="unité" value={t.unit} onChange={(e) => setTraits(traits.map((x, j) => (j === i ? { ...x, unit: e.target.value } : x)))} />
          </div>
        ))}
        <button type="button" className="text-lagoon underline underline-offset-2" onClick={() => setTraits([...traits, { trait: "", value: "", unit: "" }])}>Ajouter une mesure</button>
      </fieldset>
      <label className="block">
        <span className="mb-1 block text-kelp">Séquence d’ADN (COI, FASTA ou séquence brute, 100 pb au moins)</span>
        <textarea name="sequence" rows={4} maxLength={20000} className="field font-mono text-xs" spellCheck={false} />
      </label>
      <label className="block">
        <span className="mb-1 block text-kelp">Photographies, vidéos, sons (originaux conservés tels quels)</span>
        <input name="media" type="file" multiple accept=".jpg,.jpeg,.png,.tif,.tiff,.mp4,.mov,.mkv,.wav,.flac,.mp3" className="field py-1.5" />
      </label>
      {error && (
        <div role="alert" className="text-alert">
          {error.message}
          {error.problems.length > 0 && <ul className="list-disc pl-5">{error.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
        </div>
      )}
      <button className="btn btn-primary" disabled={busy}>{busy ? "Enregistrement…" : "Enregistrer l’observation"}</button>
    </form>
  );
}

function Observations() {
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<{ items: ObsSummary[]; total: number }>("/observations");
  const [showForm, setShowForm] = useState(false);
  const canSubmit = user && user.role !== "visiteur";
  return (
    <>
      <PageTitle title="Multi-Sense" intro="Une observation réunit médias, position, profondeur, mesures et ADN. L’analyse confronte chaque espèce candidate à chaque preuve, et dit ce qui soutient, ce qui contredit et ce qui manque. Elle ne déclare jamais une identification certaine." />
      {canSubmit && !showForm && <button className="btn btn-primary" onClick={() => setShowForm(true)}>Nouvelle observation</button>}
      {showForm && <NewObservation />}
      <section className="mt-10">
        <h2 className="font-display text-xl">Observations</h2>
        {loading && !data && <Loading />}
        {error && <ErrorNote message={error.message} onRetry={reload} />}
        {data && data.total === 0 && <p className="mt-3 text-sm text-kelp">Aucune observation pour l’instant.</p>}
        {data && data.total > 0 && (
          <ul className="mt-3 divide-y divide-shelf/70 border-y border-shelf/70">
            {data.items.map((o) => (
              <li key={o.id}>
                <Link href={`/multisense/observation?id=${o.id}`} className="flex flex-wrap items-baseline justify-between gap-3 py-3 hover:bg-deep/50">
                  <span className="min-w-0">
                    <span className="text-xs text-kelp">{o.ref}</span> <span className="font-medium">{o.title}</span>
                    <span className="block text-xs text-kelp">
                      {[o.observed_on ? formatDate(o.observed_on, false) : null, o.depth_m != null ? `${o.depth_m} m` : null, o.has_sequence ? "ADN" : null, o.files ? `${o.files} média(s)` : null].filter(Boolean).join(", ")}
                      {o.identified ? <> ; identifiée : <span className="binomial">{o.identified.name}</span></> : o.proposed ? <> ; proposé : <span className="binomial">{o.proposed.name}</span></> : null}
                    </span>
                  </span>
                  <StatusPill tone={STATUS_TONE[o.status]}>{o.status_label}</StatusPill>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

export default function MultiSensePage() {
  return <LoginRequired what="Multi-Sense"><Observations /></LoginRequired>;
}
