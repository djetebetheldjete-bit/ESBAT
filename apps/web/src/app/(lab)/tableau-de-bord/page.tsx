"use client";

import type { FeatureCollection } from "geojson";
import Link from "next/link";
import { useMemo } from "react";
import { ErrorNote, Loading, Planned, StatusPill } from "@/components/ui";
import WorldMap from "@/components/WorldMap";
import { formatDate } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { RUN_STATUS } from "@/lib/runs";
import { type Dashboard, fmtInt, type Indicator } from "@/lib/types";

const LEDGER: { key: keyof Dashboard["indicators"]; label: string; note: string }[] = [
  { key: "accepted_species", label: "Espèces au nom accepté", note: "Fiches WoRMS de rang espèce, statut « accepted »" },
  { key: "taxa", label: "Taxons dans le catalogue", note: "Tous rangs et statuts, synonymes compris" },
  { key: "occurrences", label: "Occurrences enregistrées", note: "Importées d’OBIS, avec leur jeu de données d’origine" },
  { key: "observations", label: "Observations soumises", note: "Dossiers Multi-Sense : médias, ADN, contexte" },
  { key: "reference_sequences", label: "Séquences de référence", note: "COI publiées, importées de GenBank et BOLD" },
  { key: "candidates", label: "Observations signalées par le radar", note: "Non rattachées aux références ; pas des espèces nouvelles" },
  { key: "dossiers", label: "Dossiers scientifiques", note: "Evidence Vault" },
  { key: "missions", label: "Missions enregistrées", note: "Ocean Mission Planner" },
  { key: "samples", label: "Échantillons documentés", note: "TAXONOMIA DEEP" },
  { key: "files", label: "Fichiers scientifiques originaux", note: "Photos, vidéos, sons, séquences déposés" },
];

function Value({ ind }: { ind: Indicator }) {
  if (ind.value === null) return <Planned phase={ind.planned_phase ?? 0} />;
  return <span className="font-serif text-2xl tabular-nums">{fmtInt(ind.value)}</span>;
}

const SOURCE_TONE = { ok: "ok", erreur: "fail", jamais_appelee: "wait", prevue: "muted" } as const;

export default function DashboardPage() {
  const { data, error, loading, reload } = useApi<Dashboard>("/dashboard/summary");
  const cells = useMemo<FeatureCollection>(
    () => ({
      type: "FeatureCollection",
      features: (data?.distribution.cells ?? []).map((c) => ({
        type: "Feature",
        geometry: { type: "Point", coordinates: [c.lon + data!.distribution.cell_degrees / 2, c.lat + data!.distribution.cell_degrees / 2] },
        properties: { count: c.count, lon: c.lon, lat: c.lat },
      })),
    }),
    [data],
  );

  if (loading && !data) return <Loading label="Lecture de la base" />;
  if (error) return <ErrorNote message={error.message} onRetry={reload} />;
  if (!data) return null;
  const ind = data.indicators;
  const empty = (ind.taxa.value ?? 0) === 0;

  return (
    <>
      <header className="mb-10 max-w-3xl">
        <p className="text-sm text-kelp">Tableau de bord, {formatDate(data.generated_at)}</p>
        <h1 className="font-display mt-2 text-[2.1rem] leading-tight">
          {empty ? (
            <>Le catalogue est vide : aucune espèce n’a encore été importée.</>
          ) : (
            <>
              Le catalogue réunit {fmtInt(ind.accepted_species.value)} espèce{(ind.accepted_species.value ?? 0) > 1 ? "s" : ""} au nom accepté et{" "}
              {fmtInt(ind.occurrences.value)} occurrence{(ind.occurrences.value ?? 0) > 1 ? "s" : ""} publiées.
            </>
          )}
        </h1>
        <p className="mt-3 text-kelp">
          {empty
            ? "Les fiches viennent de WoRMS et les occurrences d’OBIS, à la demande d’un chercheur ou d’un taxonomiste. Rien n’est pré-rempli."
            : "Chaque nombre est compté dans la base à l’instant ; les modules pas encore construits sont signalés comme prévus."}
        </p>
        {empty && <Link href="/catalogue" className="btn btn-primary mt-5">Ouvrir le catalogue</Link>}
      </header>

      <section aria-labelledby="registre">
        <h2 id="registre" className="sr-only">Indicateurs</h2>
        <dl className="grid border-t border-shelf sm:grid-cols-2">
          {LEDGER.map((l, i) => (
            <div key={l.key} className={`flex items-baseline justify-between gap-4 border-b border-shelf py-4 ${i % 2 === 0 ? "sm:pr-8" : "sm:border-l sm:pl-8"}`}>
              <div>
                <dt>{l.label}</dt>
                <dd className="text-xs text-kelp">{l.note}</dd>
              </div>
              <dd className="shrink-0 text-right"><Value ind={ind[l.key]} /></dd>
            </div>
          ))}
        </dl>
      </section>

      <section aria-labelledby="carte" className="mt-12">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="carte" className="font-display text-xl">Répartition des occurrences</h2>
          <p className="text-xs text-kelp">{data.distribution.note}</p>
        </div>
        <div className="mt-3">
          {data.distribution.cells.length === 0 ? (
            <p className="rounded-md border border-dashed border-shelf px-4 py-10 text-center text-sm text-kelp">
              Aucune occurrence enregistrée : la carte se remplira avec les premiers imports OBIS.
            </p>
          ) : (
            <WorldMap
              points={cells}
              weight="count"
              fit={false}
              label="Nombre d’occurrences par cellule de 10 degrés"
              popup={(p) => `<b>${Number(p.count).toLocaleString("fr-FR")}</b> occurrence(s)<br><span style="color:#8d98ab">cellule ${p.lon}° à ${Number(p.lon) + 10}° de longitude, ${p.lat}° à ${Number(p.lat) + 10}° de latitude</span>`}
            />
          )}
        </div>
      </section>

      <div className="mt-12 grid gap-10 lg:grid-cols-2">
        <section aria-labelledby="alertes">
          <h2 id="alertes" className="font-display text-xl">Alertes scientifiques</h2>
          {data.alerts.length === 0 ? (
            <p className="mt-3 text-sm text-kelp">Aucune alerte : pas d’exécution en échec cette semaine, pas de source en erreur, pas de fiche WoRMS à rafraîchir.</p>
          ) : (
            <ul className="mt-3 space-y-3">
              {data.alerts.map((a, i) => (
                <li key={i} className={`border-l-2 pl-3 text-sm ${a.level === "erreur" ? "border-alert" : "border-n-prevision"}`}>
                  <p>{a.text}</p>
                  {a.detail && <p className="text-xs text-kelp">{a.detail}</p>}
                  {a.run_id && <Link href={`/executions?id=${a.run_id}`} className="text-xs text-lagoon underline underline-offset-2">Voir l’exécution</Link>}
                </li>
              ))}
            </ul>
          )}
        </section>
        <section aria-labelledby="activite">
          <h2 id="activite" className="font-display text-xl">Activité récente du laboratoire</h2>
          {data.activity.length === 0 ? (
            <p className="mt-3 text-sm text-kelp">Aucune exécution enregistrée pour l’instant.</p>
          ) : (
            <ul className="mt-3 divide-y divide-shelf/70 text-sm">
              {data.activity.map((a) => (
                <li key={a.id} className="flex items-baseline justify-between gap-3 py-2">
                  <span className="min-w-0 truncate">{a.title}</span>
                  <span className="flex shrink-0 items-center gap-2 text-xs text-kelp">
                    {formatDate(a.started_at)}
                    <StatusPill tone={RUN_STATUS[a.status]?.tone ?? "muted"}>{RUN_STATUS[a.status]?.label ?? a.status}</StatusPill>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section aria-labelledby="sources" className="mt-12">
        <h2 id="sources" className="font-display text-xl">Connexions aux bases scientifiques</h2>
        <p className="mt-1 text-sm text-kelp">État calculé à partir du journal réel des appels ; aucune source n’est déclarée « en ligne » sans avoir répondu.</p>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <thead className="text-kelp">
              <tr className="border-b border-shelf">
                <th scope="col" className="py-2 pr-4 font-medium">Source</th>
                <th scope="col" className="py-2 pr-4 font-medium">Apport</th>
                <th scope="col" className="py-2 pr-4 font-medium">État</th>
                <th scope="col" className="py-2 font-medium">Dernier succès</th>
              </tr>
            </thead>
            <tbody>
              {data.sources.map((s) => (
                <tr key={s.key} className="border-b border-shelf/60 align-top">
                  <td className="py-3 pr-4">
                    <a href={s.docs_url} target="_blank" rel="noreferrer" className="font-medium hover:text-lagoon">{s.name}</a>
                    <p className="text-xs text-kelp">{s.provider}</p>
                  </td>
                  <td className="py-3 pr-4 text-kelp">{s.role}</td>
                  <td className="py-3 pr-4">
                    <StatusPill tone={SOURCE_TONE[s.state]}>{s.state_label}</StatusPill>
                    {s.state === "erreur" && s.last_error && <p className="mt-1 max-w-xs text-xs text-alert">{s.last_error}</p>}
                    {s.connected && <p className="mt-1 text-xs text-kelp">{s.successful_calls_24h}/{s.calls_24h} appel(s) réussi(s) en 24 h</p>}
                  </td>
                  <td className="py-3 text-kelp">{formatDate(s.last_success_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
