"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { ErrorNote, Loading, PageTitle, Planned } from "@/components/ui";
import { api, ApiError, downloadFile, formatDate, IMPORT_ROLES } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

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
        Disponible dès maintenant. Chaque fichier est conservé tel quel sous son empreinte SHA-256, sans jamais être modifié ; un même contenu n’est stocké qu’une fois.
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

export default function VaultPage() {
  const { user, ready } = useAuth();
  return (
    <>
      <PageTitle
        title="Evidence Vault"
        intro="Le dossier permanent de chaque organisme ou candidat : images originales, mesures, séquences, comparaisons, hypothèses, analyses, validations et références, avec l’historique de chaque modification."
      >
        <p className="mt-3"><Planned phase={3}>Dossiers scientifiques : phase 3</Planned></p>
      </PageTitle>
      {!ready ? <Loading /> : user ? <Files /> : (
        <p className="text-sm text-kelp">
          Les fichiers scientifiques ne sont visibles qu’après connexion. <Link href="/connexion" className="text-lagoon underline underline-offset-2">Se connecter</Link>
        </p>
      )}
    </>
  );
}
