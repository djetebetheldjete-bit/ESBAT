"use client";

import type { FeatureCollection } from "geojson";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ErrorNote, Loading, NatureBadge, SciName, StatusPill } from "@/components/ui";
import { GbifPanel, References, ReferenceImages } from "@/components/TaxonExtras";
import WorldMap, { escapeHtml } from "@/components/WorldMap";
import { api, ApiError, CURATOR_ROLES, formatDate, IMPORT_ROLES } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { RUN_STATUS } from "@/lib/runs";
import { fmtInt, STATUS_FR, type TaxonDetail } from "@/lib/types";

type OccFC = FeatureCollection & { meta: { total_stored: number; returned: number; blurred: boolean; blur_degrees: number | null; limits: string[] } };

const ITALIC_RANKS = ["genus", "subgenus", "species", "subspecies"];

function Lineage({ items }: { items: TaxonDetail["classification"] }) {
  return (
    <ol className="relative mt-3 border-l border-lagoon/40 pl-5">
      {items.map((c, i) => {
        const last = i === items.length - 1;
        return (
          <li key={c.aphia_id} className="relative py-1">
            <span className={`absolute -left-[1.53rem] top-[0.72rem] h-2 w-2 rounded-full ${last ? "bg-ocean" : "bg-lagoon/70"}`} aria-hidden="true" />
            <span className="inline-block w-24 text-xs text-kelp">{c.rank}</span>
            <span className={`font-serif ${ITALIC_RANKS.includes(c.rank.toLowerCase()) ? "italic" : ""} ${last ? "text-ocean" : ""}`}>{c.name}</span>
          </li>
        );
      })}
    </ol>
  );
}

function OccurrenceImport({ taxon, onDone }: { taxon: TaxonDetail; onDone: () => void }) {
  const [max, setMax] = useState(1000);
  const [runId, setRunId] = useState<string | null>(
    taxon.last_occurrence_import && ["en_attente", "en_cours"].includes(taxon.last_occurrence_import.status) ? taxon.last_occurrence_import.run_id : null,
  );
  const [state, setState] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!runId) return;
    const t = setInterval(async () => {
      try {
        const r = await api<{ status: string; error: string | null }>(`/runs/${runId}`);
        setState(r.status);
        if (r.status === "reussie" || r.status === "echouee") {
          clearInterval(t);
          setRunId(null);
          if (r.status === "echouee") setError(r.error ?? "Import en échec");
          onDone();
        }
      } catch {
        /* nouvel essai au prochain passage */
      }
    }, 2500);
    return () => clearInterval(t);
  }, [runId, onDone]);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const r = await api<{ run_id: string }>(`/taxa/${taxon.id}/occurrences/import`, { method: "POST", body: JSON.stringify({ max_records: max }) });
      setState("en_attente");
      setRunId(r.run_id);
    } catch (err) {
      setError((err as ApiError).message);
    }
  }

  return (
    <form onSubmit={start} className="mt-4 flex flex-wrap items-end gap-3 text-sm">
      <label>
        <span className="mb-1 block text-kelp">Occurrences à importer d’OBIS (au plus)</span>
        <input type="number" min={1} max={5000} value={max} onChange={(e) => setMax(Number(e.target.value))} className="field w-36" />
      </label>
      <button className="btn btn-primary" disabled={Boolean(runId)}>{runId ? "Import en cours…" : "Importer les occurrences"}</button>
      {state && runId && <span className="text-kelp" aria-live="polite">{RUN_STATUS[state]?.label ?? state} : traitement par le worker</span>}
      {error && <p className="w-full text-alert" role="alert">{error}</p>}
    </form>
  );
}

function Sensitivity({ taxon, onDone }: { taxon: TaxonDetail; onDone: () => void }) {
  const [reason, setReason] = useState(taxon.sensitive_reason ?? "");
  const [error, setError] = useState<string | null>(null);
  async function save(sensitive: boolean) {
    setError(null);
    try {
      await api(`/taxa/${taxon.id}/sensitivity`, { method: "PATCH", body: JSON.stringify({ sensitive, reason: reason || null }) });
      onDone();
    } catch (err) {
      setError((err as ApiError).message);
    }
  }
  return (
    <div className="mt-4 text-sm">
      {taxon.sensitive ? (
        <button className="btn btn-quiet py-1.5" onClick={() => save(false)}>Retirer la protection</button>
      ) : (
        <div className="flex flex-wrap items-end gap-3">
          <label className="min-w-64 flex-1">
            <span className="mb-1 block text-kelp">Motif de protection (catégorie UICN et sa source, par exemple)</span>
            <input className="field" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} />
          </label>
          <button className="btn btn-quiet" onClick={() => save(true)}>Protéger les coordonnées</button>
        </div>
      )}
      {error && <p className="mt-2 text-alert" role="alert">{error}</p>}
    </div>
  );
}

function Fiche({ id }: { id: string }) {
  const { user } = useAuth();
  const { data: t, error, loading, reload } = useApi<TaxonDetail>(`/taxa/${id}`);
  const occ = useApi<OccFC>(`/taxa/${id}/occurrences`);
  const reloadAll = () => { reload(); occ.reload(); };

  if (loading && !t) return <Loading label="Lecture de la fiche" />;
  if (error) return <ErrorNote message={error.message} onRetry={reload} />;
  if (!t) return null;
  const canImport = user && IMPORT_ROLES.includes(user.role);
  const canCurate = user && CURATOR_ROLES.includes(user.role);
  const s = t.occurrence_stats;
  const habitats = [t.habitat.marine && "marin", t.habitat.brackish && "saumâtre", t.habitat.freshwater && "eau douce", t.habitat.terrestrial && "terrestre"].filter(Boolean);

  return (
    <article>
      <Link href="/catalogue" className="text-sm text-lagoon underline underline-offset-2">Catalogue</Link>
      <header className="mt-5 max-w-4xl">
        <p className="text-sm text-kelp">
          {t.rank ?? "Rang inconnu"}, {STATUS_FR[t.status ?? ""] ?? t.status ?? "statut inconnu"}
          {t.is_extinct ? ", éteint" : ""}, AphiaID {t.aphia_id}
        </p>
        <h1 className="mt-2 text-[2.6rem] leading-tight md:text-5xl">
          <SciName name={t.scientific_name} rank={t.rank} />
        </h1>
        {t.authority && <p className="mt-1 text-lg text-kelp">{t.authority}</p>}
        {t.vernaculars.length > 0 && (
          <p className="mt-3 text-sm">{t.vernaculars.slice(0, 6).map((v) => `${v.name}${v.language ? ` (${v.language})` : ""}`).join(", ")}</p>
        )}
        <div className="mt-4 flex flex-wrap gap-2"><NatureBadge nature="referentiel" />{t.sensitive && <StatusPill tone="wait">Espèce sensible</StatusPill>}</div>
        {t.status !== "accepted" && t.valid_name && (
          <p className="mt-5 border-l-2 border-n-prevision pl-3 text-sm">
            Ce nom n’est pas accepté par WoRMS{t.unaccept_reason ? ` (${t.unaccept_reason})` : ""}. Nom valide :{" "}
            {t.valid_taxon ? (
              <Link href={`/catalogue/fiche?id=${t.valid_taxon.id}`} className="binomial text-lagoon underline underline-offset-2">{t.valid_taxon.scientific_name}</Link>
            ) : (
              <span className="binomial">{t.valid_name}</span>
            )}{" "}
            {t.valid_authority}
          </p>
        )}
      </header>

      <div className="mt-10 grid gap-10 lg:grid-cols-[1.1fr_1fr]">
        <section aria-labelledby="classification">
          <h2 id="classification" className="font-display text-xl">Classification</h2>
          {t.classification.length ? <Lineage items={t.classification} /> : <p className="mt-2 text-sm text-kelp">Classification non fournie par WoRMS.</p>}
          {habitats.length > 0 && <p className="mt-4 text-sm"><span className="text-kelp">Milieu selon WoRMS :</span> {habitats.join(", ")}</p>}
          <h2 className="font-display mt-8 text-xl">Synonymes</h2>
          {t.synonyms.length === 0 ? (
            <p className="mt-2 text-sm text-kelp">Aucun synonyme enregistré dans WoRMS.</p>
          ) : (
            <ul className="mt-2 space-y-1 text-sm">
              {t.synonyms.map((y) => (
                <li key={y.aphia_id}><span className="binomial">{y.name}</span> <span className="text-kelp">{y.authority}{y.reason ? `, ${y.reason}` : ""}</span></li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="provenance" className="text-sm">
          <h2 id="provenance" className="font-display text-xl">Sources et citation</h2>
          <dl className="mt-3 space-y-3">
            <div><dt className="text-kelp">Fiche WoRMS</dt><dd>{t.provenance.worms.url ? <a href={t.provenance.worms.url} target="_blank" rel="noreferrer" className="break-all text-lagoon underline underline-offset-2">{t.provenance.worms.url}</a> : "—"}</dd></div>
            {t.provenance.worms.lsid && <div><dt className="text-kelp">LSID</dt><dd className="break-all">{t.provenance.worms.lsid}</dd></div>}
            <div><dt className="text-kelp">Lue le</dt><dd>{formatDate(t.provenance.worms.fetched_at)}{t.provenance.worms.modified ? `, modifiée chez WoRMS le ${formatDate(t.provenance.worms.modified, false)}` : ""}</dd></div>
            <div><dt className="text-kelp">Empreinte de la réponse</dt><dd className="break-all text-xs">{t.provenance.worms.sha256}</dd></div>
            <div><dt className="text-kelp">Citer WoRMS</dt><dd>{t.provenance.worms.citation}</dd></div>
            <div><dt className="text-kelp">Citer OBIS</dt><dd>{t.provenance.obis.citation}</dd></div>
          </dl>
          {t.provenance.worms.run_id && (
            <Link href={`/executions?id=${t.provenance.worms.run_id}`} className="mt-3 inline-block text-lagoon underline underline-offset-2">Exécution d’import</Link>
          )}
        </section>
      </div>

      <section aria-labelledby="occurrences" className="mt-14">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="occurrences" className="font-display text-xl">Occurrences publiées</h2>
          <a href={t.provenance.obis.url} target="_blank" rel="noreferrer" className="text-sm text-lagoon underline underline-offset-2">Voir sur OBIS</a>
        </div>
        <p className="mt-1 text-sm text-kelp">
          {fmtInt(t.occurrences)} occurrence(s) enregistrée(s)
          {t.obis_total_records != null ? `, sur ${fmtInt(t.obis_total_records)} annoncée(s) par OBIS lors du dernier import` : ""}.
          {s.year_min != null && ` Années ${s.year_min} à ${s.year_max}.`}
          {s.depth_min_m != null && ` Profondeurs publiées de ${fmtInt(s.depth_min_m)} à ${fmtInt(s.depth_max_m)} m.`}
        </p>
        {occ.data?.meta.blurred && (
          <p className="mt-3 border-l-2 border-n-prevision pl-3 text-sm">
            Espèce protégée : positions ramenées au centre de cellules de {occ.data.meta.blur_degrees}°. Les chercheurs, taxonomistes et administrateurs voient les positions précises.
          </p>
        )}
        <div className="mt-4">
          {occ.error && <ErrorNote message={occ.error.message} onRetry={occ.reload} />}
          {occ.data && occ.data.features.length > 0 && (
            <WorldMap
              points={occ.data}
              label={`Occurrences de ${t.scientific_name}`}
              popup={(p) =>
                p.blurred
                  ? "Position floutée (espèce protégée)"
                  : `<b>${escapeHtml(p.event_date ?? "date inconnue")}</b><br>${p.min_depth_m != null ? `${escapeHtml(p.min_depth_m)} à ${escapeHtml(p.max_depth_m)} m<br>` : ""}<span style="color:#8d98ab">${escapeHtml(p.dataset_name ?? p.dataset_id ?? "")}</span><br><a href="${escapeHtml(p.url)}" target="_blank" rel="noreferrer" style="color:#7cc4ff">Enregistrement OBIS</a>`
              }
            />
          )}
          {occ.data && occ.data.features.length === 0 && (
            <p className="rounded-md border border-dashed border-shelf px-4 py-8 text-sm text-kelp">
              Aucune occurrence enregistrée pour ce taxon. {canImport ? "Importez-les depuis OBIS ci-dessous." : ""}
            </p>
          )}
        </div>
        {canImport && <OccurrenceImport taxon={t} onDone={reloadAll} />}
        {t.last_occurrence_import && (
          <p className="mt-3 text-xs text-kelp">
            Dernier import : {formatDate(t.last_occurrence_import.started_at)}, {RUN_STATUS[t.last_occurrence_import.status]?.label ?? t.last_occurrence_import.status}.{" "}
            <Link href={`/executions?id=${t.last_occurrence_import.run_id}`} className="underline underline-offset-2">Détail</Link>
          </p>
        )}
        <ul className="mt-5 list-disc space-y-1 pl-5 text-xs text-kelp">{t.limits.map((l) => <li key={l}>{l}</li>)}</ul>

        {s.datasets.length > 0 && (
          <>
            <h3 className="font-display mt-8 text-lg">Jeux de données à citer</h3>
            <ul className="mt-2 divide-y divide-shelf/60 text-sm">
              {s.datasets.map((d) => (
                <li key={d.id} className="flex items-baseline justify-between gap-3 py-2">
                  <a href={`https://obis.org/dataset/${d.id}`} target="_blank" rel="noreferrer" className="min-w-0 hover:text-lagoon">{d.title ?? d.id}</a>
                  <span className="shrink-0 text-kelp">{fmtInt(d.records)}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>

      <GbifPanel taxonId={t.id} canImport={Boolean(canImport)} onImported={reloadAll} />
      <References taxonId={t.id} canImport={Boolean(canImport)} loggedIn={Boolean(user)} />
      <ReferenceImages taxonId={t.id} />

      {canCurate && (
        <section aria-labelledby="protection" className="mt-14 border-t border-shelf pt-6">
          <h2 id="protection" className="font-display text-xl">Protection des coordonnées</h2>
          <p className="mt-1 max-w-2xl text-sm text-kelp">
            {t.sensitive
              ? `Protégée : ${t.sensitive_reason}. Les visiteurs et les étudiants ne voient que des positions floutées.`
              : "Réservé aux taxonomistes et aux administrateurs. La décision et son motif sont inscrits au journal d’audit."}
          </p>
          <Sensitivity taxon={t} onDone={reloadAll} />
        </section>
      )}
    </article>
  );
}

function FicheFromQuery() {
  const id = useSearchParams().get("id");
  if (!id) return <ErrorNote message="Aucun taxon indiqué." />;
  return <Fiche id={id} />;
}

export default function FichePage() {
  return <Suspense fallback={<Loading />}><FicheFromQuery /></Suspense>;
}
