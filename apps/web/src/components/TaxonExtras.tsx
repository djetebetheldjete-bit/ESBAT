"use client";

import { useEffect, useState } from "react";
import { api, ApiError, downloadFile, formatDate } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { RUN_STATUS } from "@/lib/runs";
import { ErrorNote } from "./ui";

interface Refs {
  items: { source: string; accession: string; name: string; length: number; bin_uri: string | null; country: string | null; url: string | null }[];
  total: number;
  by_source: Record<string, number>;
  last_import: { run_id: string; status: string; started_at: string; error: string | null } | null;
  limits: string[];
}
interface Images {
  annotations: number | null;
  images: { uuid: string; url: string; width: number; height: number; depth_m: number | null; boxes: { x: number; y: number; width: number; height: number }[] }[];
  note: string;
}
interface Gbif { match_type: string | null; confidence: number | null; usage_key: number | null; scientific_name: string | null; status: string | null; url: string | null }

/** Lance une exécution en file d'attente et suit son statut jusqu'à la fin. */
function useQueued(onDone: () => void) {
  const [runId, setRunId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!runId) return;
    const t = setInterval(async () => {
      try {
        const r = await api<{ status: string; error: string | null }>(`/runs/${runId}`);
        if (r.status === "reussie" || r.status === "echouee") {
          clearInterval(t);
          setRunId(null);
          if (r.status === "echouee") setError(r.error ?? "Échec");
          onDone();
        }
      } catch {
        /* nouvel essai */
      }
    }, 2500);
    return () => clearInterval(t);
  }, [runId, onDone]);
  async function start(path: string, body: object) {
    setError(null);
    try {
      setRunId((await api<{ run_id: string }>(path, { method: "POST", body: JSON.stringify(body) })).run_id);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }
  return { running: Boolean(runId), error, start };
}

export function References({ taxonId, canImport, loggedIn }: { taxonId: string; canImport: boolean; loggedIn: boolean }) {
  const { data, error, reload } = useApi<Refs>(`/taxa/${taxonId}/references`);
  const q = useQueued(reload);
  return (
    <section aria-labelledby="refs" className="mt-14">
      <h2 id="refs" className="font-display text-xl">Séquences de référence (COI)</h2>
      {error && <ErrorNote message={error.message} onRetry={reload} />}
      {data && (
        <>
          <p className="mt-1 text-sm text-kelp">
            {data.total === 0 ? "Aucune séquence importée." : `${data.total} séquence(s) : ${Object.entries(data.by_source).map(([k, v]) => `${v} ${k === "ncbi" ? "GenBank" : "BOLD"}`).join(", ")}.`}
            {data.last_import && ` Dernier import : ${formatDate(data.last_import.started_at)}, ${RUN_STATUS[data.last_import.status]?.label ?? data.last_import.status}.`}
          </p>
          {data.total > 0 && (
            <div className="mt-3 max-h-72 overflow-auto rounded-md border border-shelf">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-deep text-kelp"><tr><th className="px-3 py-1.5 text-left font-normal">Identifiant</th><th className="text-left font-normal">Déposée sous</th><th className="text-right font-normal">Longueur</th><th className="px-3 text-left font-normal">BIN, pays</th></tr></thead>
                <tbody>
                  {data.items.map((r) => (
                    <tr key={r.source + r.accession} className="border-t border-shelf/60">
                      <td className="px-3 py-1.5">{r.url ? <a href={r.url} target="_blank" rel="noreferrer" className="hover:text-lagoon">{r.accession}</a> : r.accession} <span className="text-xs text-kelp">{r.source === "ncbi" ? "GenBank" : "BOLD"}</span></td>
                      <td className="binomial">{r.name}</td>
                      <td className="text-right">{r.length} pb</td>
                      <td className="px-3 text-kelp">{[r.bin_uri, r.country].filter(Boolean).join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <ul className="mt-2 list-disc pl-5 text-xs text-kelp">{data.limits.map((l) => <li key={l}>{l}</li>)}</ul>
        </>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-4 text-sm">
        {canImport && <button className="btn btn-primary" disabled={q.running} onClick={() => q.start(`/taxa/${taxonId}/references/import`, {})}>{q.running ? "Import en cours…" : "Importer depuis GenBank et BOLD"}</button>}
        {loggedIn && data && data.total > 0 && <button className="text-lagoon underline underline-offset-2" onClick={() => downloadFile(`/taxa/${taxonId}/references.fasta`, "references.fasta")}>Télécharger en FASTA</button>}
        {q.error && <span className="text-alert" role="alert">{q.error}</span>}
      </div>
    </section>
  );
}

export function GbifPanel({ taxonId, canImport, onImported }: { taxonId: string; canImport: boolean; onImported: () => void }) {
  const { data, error } = useApi<Gbif>(`/taxa/${taxonId}/gbif`);
  const q = useQueued(onImported);
  const [max, setMax] = useState(1000);
  return (
    <section aria-labelledby="gbif" className="mt-14">
      <h2 id="gbif" className="font-display text-xl">GBIF</h2>
      {error && <p className="mt-1 text-sm text-alert">{error.message}</p>}
      {data && (
        <p className="mt-1 text-sm">
          {data.usage_key ? (
            <>Correspondance {data.match_type === "EXACT" ? "exacte" : (data.match_type ?? "").toLowerCase()} avec <a href={data.url ?? "#"} target="_blank" rel="noreferrer" className="text-lagoon underline underline-offset-2">{data.scientific_name}</a> (statut GBIF : {data.status?.toLowerCase()}, confiance {data.confidence} %).</>
          ) : (
            <span className="text-kelp">GBIF ne trouve pas ce nom.</span>
          )}
        </p>
      )}
      {canImport && data?.usage_key && (
        <div className="mt-3 flex flex-wrap items-end gap-3 text-sm">
          <label><span className="mb-1 block text-kelp">Occurrences GBIF à importer (au plus)</span><input type="number" min={1} max={5000} value={max} onChange={(e) => setMax(Number(e.target.value))} className="field w-36" /></label>
          <button className="btn btn-quiet" disabled={q.running} onClick={() => q.start(`/taxa/${taxonId}/gbif/import`, { max_records: max })}>{q.running ? "Import en cours…" : "Importer depuis GBIF"}</button>
          {q.error && <span className="text-alert" role="alert">{q.error}</span>}
          <p className="w-full text-xs text-kelp">OBIS publie aussi ses données via GBIF : des doublons entre les deux sources sont possibles.</p>
        </div>
      )}
    </section>
  );
}

export function ReferenceImages({ taxonId }: { taxonId: string }) {
  const { data, error } = useApi<Images>(`/taxa/${taxonId}/images`);
  return (
    <section aria-labelledby="images" className="mt-14">
      <h2 id="images" className="font-display text-xl">Images de référence (FathomNet)</h2>
      {error && <p className="mt-1 text-sm text-alert">{error.message}</p>}
      {data && data.images.length === 0 && <p className="mt-1 text-sm text-kelp">Aucune image annotée sous ce nom dans FathomNet.</p>}
      {data && data.images.length > 0 && (
        <>
          <p className="mt-1 text-sm text-kelp">{data.annotations != null ? `${data.annotations} annotation(s) dans FathomNet. ` : ""}{data.note}</p>
          <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
            {data.images.map((img) => (
              <a key={img.uuid} href={img.url} target="_blank" rel="noreferrer" className="group relative block overflow-hidden rounded-md border border-shelf">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={img.url} alt={`Image de référence FathomNet ${img.uuid}`} loading="lazy" className="aspect-video w-full object-cover" />
                {img.boxes.map((b, i) => (
                  <span key={i} aria-hidden="true" className="absolute border-2 border-ocean"
                    style={{ left: `${(b.x / img.width) * 100}%`, top: `${(b.y / img.height) * 100}%`, width: `${(b.width / img.width) * 100}%`, height: `${(b.height / img.height) * 100}%` }} />
                ))}
                {img.depth_m != null && <span className="absolute bottom-1 right-1 rounded bg-abyss/80 px-1.5 text-[11px]">{Math.round(img.depth_m)} m</span>}
              </a>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
