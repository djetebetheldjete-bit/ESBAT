"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import { api, ApiError, downloadFile, formatDate, IMPORT_ROLES } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import type { ObsSummary } from "@/lib/types";

interface StoredFile { id: string; sha256: string; original_name: string; kind: string; media_type: string; size: number; description: string | null; created_at: string; uploaded_by: string | null }

const KIND_FR: Record<string, string> = { image: "Image", video: "Vidéo", audio: "Son", sequence: "Séquence", document: "Document" };
const ACCEPT = ".jpg,.jpeg,.png,.tif,.tiff,.mp4,.mov,.mkv,.wav,.flac,.mp3,.fasta,.fa,.fas,.fastq,.gb,.gbk,.ab1,.pdf,.csv";

function size(n: number) {
  return n < 1e6 ? `${(n / 1e3).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} ko` : `${(n / 1e6).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} Mo`;
}

function Files() {
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<{ items: StoredFile[]; total: number }>("/files");
  const form = useRef<HTMLFormElement>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const canUpload = user && IMPORT_ROLES.includes(user.role);

  async function upload(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    if (!(fd.get("file") as File)?.size) return setMsg({ ok: false, text: "Choisissez un fichier." });
    setBusy(true);
    setMsg(null);
    try {
      const f = await api<StoredFile>("/files", { method: "POST", body: fd });
      setMsg({ ok: true, text: `Déposé : ${f.original_name}, empreinte ${f.sha256.slice(0, 16)}…` });
      form.current?.reset();
      reload();
    } catch (err) {
      setMsg({ ok: false, text: (err as ApiError).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="files" className="mt-10">
      <h2 id="files" className="font-display text-xl">Fichiers originaux</h2>
      <p className="mt-1 max-w-2xl text-sm text-kelp">
        Chaque fichier est conservé tel quel sous son empreinte SHA-256, sans jamais être modifié ; un même contenu n’est stocké qu’une fois.
      </p>
      {canUpload && (
        <form ref={form} onSubmit={upload} className="mt-4 flex flex-wrap items-end gap-3 text-sm">
          <label>
            <span className="mb-1 block text-kelp">Fichier (image, vidéo, son, séquence, PDF, CSV)</span>
            <input name="file" type="file" accept={ACCEPT} className="field py-1.5" />
          </label>
          <label className="min-w-64 flex-1">
            <span className="mb-1 block text-kelp">Description (facultatif)</span>
            <input name="description" className="field" maxLength={2000} />
          </label>
          <button className="btn btn-primary" disabled={busy}>{busy ? "Dépôt…" : "Déposer"}</button>
          {msg && <p className={`w-full ${msg.ok ? "text-lagoon" : "text-alert"}`} role="status">{msg.text}</p>}
        </form>
      )}
      <div className="mt-5">
        {loading && !data && <Loading />}
        {error && <ErrorNote message={error.message} onRetry={reload} />}
        {data && data.total === 0 && <p className="text-sm text-kelp">Aucun fichier déposé.</p>}
        {data && data.total > 0 && (
          <ul className="divide-y divide-shelf/70 border-y border-shelf/70 text-sm">
            {data.items.map((f) => (
              <li key={f.id} className="flex flex-wrap items-baseline justify-between gap-3 py-2.5">
                <span className="min-w-0">
                  <span className="font-medium">{f.original_name}</span>
                  <span className="block text-xs text-kelp">
                    {KIND_FR[f.kind] ?? f.kind}, {size(f.size)}, {formatDate(f.created_at)}{f.uploaded_by ? `, ${f.uploaded_by}` : ""}
                    {f.description ? ` — ${f.description}` : ""}
                  </span>
                  <span className="block break-all text-[11px] text-kelp/80">sha256 {f.sha256}</span>
                </span>
                <button className="text-lagoon underline underline-offset-2" onClick={() => downloadFile(`/files/${f.id}/download`, f.original_name)}>Télécharger</button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

interface DossierRow { id: string; ref: string; title: string; status: string; observations: number; analyses: number; hypotheses: number; created_by: string | null; created_at: string; reviewed: boolean }

function Dossiers() {
  const { user } = useAuth();
  const router = useRouter();
  const member = user && user.role !== "visiteur";
  const list = useApi<DossierRow[]>(member ? "/vault/dossiers" : null);
  const obs = useApi<{ items: ObsSummary[] }>(member ? "/observations" : null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (!member) return <p className="text-sm text-kelp">Les dossiers contiennent des positions précises : ils sont réservés aux membres (chercheurs, taxonomistes, étudiants).</p>;

  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setErr(null);
    try {
      const d = await api<{ id: string }>("/vault/dossiers", { method: "POST", body: JSON.stringify({ title: f.get("title"), summary: f.get("summary") || null, observation_ids: f.getAll("obs") }) });
      router.push(`/vault/dossier?id=${d.id}`);
    } catch (e2) {
      setErr((e2 as ApiError).message);
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="dossiers">
      <h2 id="dossiers" className="font-display text-xl">Dossiers scientifiques</h2>
      <div className="mt-3">
        {list.loading && !list.data && <Loading />}
        {list.error && <ErrorNote message={list.error.message} onRetry={list.reload} />}
        {list.data && list.data.length === 0 && <p className="text-sm text-kelp">Aucun dossier ouvert pour l’instant.</p>}
        {list.data && list.data.length > 0 && (
          <ul className="divide-y divide-shelf/70 border-y border-shelf/70 text-sm">
            {list.data.map((d) => (
              <li key={d.id}>
                <Link href={`/vault/dossier?id=${d.id}`} className="flex flex-wrap items-baseline justify-between gap-3 py-3 hover:bg-deep/50">
                  <span><span className="text-kelp">{d.ref}</span> {d.title}
                    <span className="block text-xs text-kelp">{d.observations} observation(s), {d.analyses} analyse(s) rattachée(s), {d.hypotheses} hypothèse(s) · {d.created_by}, {formatDate(d.created_at, false)}</span></span>
                  <span className="flex gap-2">{d.status === "clos" && <StatusPill tone="muted">Clos</StatusPill>}{d.reviewed ? <StatusPill tone="ok">Rapport relu</StatusPill> : <StatusPill tone="wait">Brouillon</StatusPill>}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
      <details className="mt-5 max-w-3xl text-sm">
        <summary className="cursor-pointer text-lagoon">Ouvrir un dossier</summary>
        <form onSubmit={create} className="mt-3 space-y-3">
          <label className="block"><span className="mb-1 block text-kelp">Titre</span><input name="title" required minLength={3} maxLength={300} className="field" /></label>
          <label className="block"><span className="mb-1 block text-kelp">Résumé (facultatif)</span><textarea name="summary" maxLength={5000} rows={3} className="field" /></label>
          <fieldset>
            <legend className="mb-1 text-kelp">Observations à rattacher</legend>
            <div className="max-h-56 overflow-auto rounded-md border border-shelf p-2">
              {(obs.data?.items ?? []).length === 0 ? <p className="text-kelp">Aucune observation. <Link href="/multisense" className="text-lagoon underline underline-offset-2">Soumettre une observation</Link></p> :
                obs.data!.items.map((o) => <label key={o.id} className="flex items-center gap-2 py-0.5"><input type="checkbox" name="obs" value={o.id} />{o.ref} · {o.title} <span className="text-xs text-kelp">({o.status_label})</span></label>)}
            </div>
          </fieldset>
          <button className="btn btn-primary" disabled={busy}>{busy ? "Création…" : "Créer le dossier"}</button>
          {err && <ErrorNote message={err} />}
        </form>
      </details>
    </section>
  );
}

export default function VaultPage() {
  const { user, ready } = useAuth();
  return (
    <>
      <PageTitle
        title="Evidence Vault"
        intro="Le dossier permanent de chaque organisme ou candidat : images originales, mesures, séquences, comparaisons, hypothèses, analyses, validations et références, avec l’historique de chaque modification."
      />
      {!ready ? <Loading /> : user ? <><Dossiers /><Files /></> : (
        <p className="text-sm text-kelp">
          Les fichiers scientifiques ne sont visibles qu’après connexion. <Link href="/connexion" className="text-lagoon underline underline-offset-2">Se connecter</Link>
        </p>
      )}
    </>
  );
}
