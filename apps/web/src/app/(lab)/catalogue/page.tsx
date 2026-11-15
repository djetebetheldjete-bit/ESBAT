"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ErrorNote, Loading, PageTitle, SciName } from "@/components/ui";
import { api, ApiError, IMPORT_ROLES } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { fmtInt, STATUS_FR, type TaxonSummary, type WormsResult } from "@/lib/types";

interface TaxaPage { items: TaxonSummary[]; total: number; page: number; page_size: number }

function WormsImport() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<WormsResult[] | null>(null);
  const [busy, setBusy] = useState<number | "search" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function search(e: React.FormEvent) {
    e.preventDefault();
    if (q.trim().length < 3) return setError("Saisissez au moins 3 caractères.");
    setBusy("search");
    setError(null);
    try {
      const r = await api<{ results: WormsResult[] }>(`/worms/search?q=${encodeURIComponent(q.trim())}`);
      setResults(r.results);
    } catch (err) {
      setError((err as ApiError).message);
    } finally {
      setBusy(null);
    }
  }

  async function importTaxon(aphia: number) {
    setBusy(aphia);
    setError(null);
    try {
      const r = await api<{ taxon_id: string }>("/taxa/import", { method: "POST", body: JSON.stringify({ aphia_id: aphia }) });
      router.push(`/catalogue/fiche?id=${r.taxon_id}`);
    } catch (err) {
      setError((err as ApiError).message);
      setBusy(null);
    }
  }

  return (
    <section aria-labelledby="worms" className="rounded-md border border-shelf bg-deep/40 p-5">
      <h2 id="worms" className="font-display text-xl">Ajouter une espèce depuis WoRMS</h2>
      <p className="mt-1 text-sm text-kelp">
        Recherche en direct dans le World Register of Marine Species. Seule une fiche réellement lue chez WoRMS entre au catalogue,
        avec sa classification, ses synonymes et la date de lecture.
      </p>
      <form onSubmit={search} role="search" className="mt-4 flex max-w-xl flex-col gap-2 sm:flex-row">
        <label htmlFor="worms-q" className="sr-only">Nom scientifique</label>
        <input id="worms-q" className="field" placeholder="Nom scientifique, ex. Thunnus albacares" value={q} onChange={(e) => setQ(e.target.value)} />
        <button className="btn btn-primary shrink-0" disabled={busy !== null}>{busy === "search" ? "Recherche…" : "Chercher dans WoRMS"}</button>
      </form>
      {error && <div className="mt-3"><ErrorNote message={error} /></div>}
      {results && results.length === 0 && <p className="mt-4 text-sm text-kelp">WoRMS ne connaît aucun nom marin correspondant.</p>}
      {results && results.length > 0 && (
        <ul className="mt-4 divide-y divide-shelf/70 border-y border-shelf/70">
          {results.map((r) => (
            <li key={r.aphia_id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <SciName name={r.scientific_name} rank={r.rank} authority={r.authority} className="text-lg" />
                <p className="text-xs text-kelp">
                  {r.rank ?? "rang inconnu"}, {STATUS_FR[r.status ?? ""] ?? r.status}
                  {r.status !== "accepted" && r.valid_name ? <> ; nom valide : <span className="binomial">{r.valid_name}</span></> : null}
                  {r.family ? `, ${r.family}` : ""}, AphiaID{" "}
                  {r.url ? <a href={r.url} target="_blank" rel="noreferrer" className="underline underline-offset-2">{r.aphia_id}</a> : r.aphia_id}
                </p>
              </div>
              {r.in_catalog ? (
                <span className="text-xs text-kelp">Déjà au catalogue</span>
              ) : (
                <button className="btn btn-quiet py-1.5 text-sm" onClick={() => importTaxon(r.aphia_id)} disabled={busy !== null}>
                  {busy === r.aphia_id ? "Import…" : "Importer la fiche"}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function CataloguePage() {
  const { user } = useAuth();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useApi<TaxaPage>(`/taxa?page=${page}&page_size=25${query ? `&q=${encodeURIComponent(query)}` : ""}`);
  const canImport = user && IMPORT_ROLES.includes(user.role);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <PageTitle title="Catalogue" intro="Les espèces importées depuis WoRMS, avec leurs occurrences OBIS. La recherche porte sur le nom, la famille et la classe." />
      <form onSubmit={(e) => { e.preventDefault(); setPage(1); setQuery(q.trim()); }} role="search" className="flex max-w-xl gap-2">
        <label htmlFor="cat-q" className="sr-only">Rechercher dans le catalogue</label>
        <input id="cat-q" className="field" placeholder="Nom, famille ou classe" value={q} onChange={(e) => setQ(e.target.value)} />
        <button className="btn btn-quiet shrink-0">Rechercher</button>
      </form>

      <div className="mt-6">
        {loading && !data && <Loading />}
        {error && <ErrorNote message={error.message} onRetry={reload} />}
        {data && data.total === 0 && (
          <p className="rounded-md border border-dashed border-shelf px-4 py-8 text-sm text-kelp">
            {query ? `Aucun taxon du catalogue ne correspond à « ${query} ».` : "Le catalogue est vide."}{" "}
            {canImport ? "Ajoutez une espèce depuis WoRMS ci-dessous." : user ? "Un chercheur ou un taxonomiste peut importer des espèces depuis WoRMS." : "Connectez-vous avec un rôle de chercheur ou de taxonomiste pour importer des espèces."}
          </p>
        )}
        {data && data.total > 0 && (
          <>
            <ul className="divide-y divide-shelf/70 border-y border-shelf/70">
              {data.items.map((t) => (
                <li key={t.id}>
                  <Link href={`/catalogue/fiche?id=${t.id}`} className="flex flex-wrap items-baseline justify-between gap-3 py-3 hover:bg-deep/50">
                    <span className="min-w-0">
                      <SciName name={t.scientific_name} rank={t.rank} authority={t.authority} className="text-lg" />
                      <span className="block text-xs text-kelp">
                        {[t.vernacular, t.class_name, t.family, t.status !== "accepted" ? STATUS_FR[t.status ?? ""] ?? t.status : null].filter(Boolean).join(", ")}
                        {t.sensitive && <span className="ml-2 text-planned">espèce sensible</span>}
                      </span>
                    </span>
                    <span className="text-sm text-kelp">{fmtInt(t.occurrences)} occurrence{(t.occurrences ?? 0) > 1 ? "s" : ""}</span>
                  </Link>
                </li>
              ))}
            </ul>
            <div className="mt-3 flex items-center justify-between text-sm text-kelp">
              <span>{fmtInt(data.total)} taxon(s)</span>
              {pages > 1 && (
                <span className="flex items-center gap-3">
                  <button className="underline disabled:no-underline disabled:opacity-40" disabled={page <= 1} onClick={() => setPage(page - 1)}>Précédents</button>
                  <span>page {page} sur {pages}</span>
                  <button className="underline disabled:no-underline disabled:opacity-40" disabled={page >= pages} onClick={() => setPage(page + 1)}>Suivants</button>
                </span>
              )}
            </div>
          </>
        )}
      </div>

      <div className="mt-12">{canImport ? <WormsImport /> : null}</div>
    </>
  );
}
