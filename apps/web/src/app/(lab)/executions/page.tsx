"use client";

import LoginRequired from "@/components/LoginRequired";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import { formatDate } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { RUN_STATUS, TRIGGER_LABELS, type Run, type RunPage } from "@/lib/runs";

function RunDetail({ id }: { id: string }) {
  const { data: r, error, loading, reload } = useApi<Run>(`/runs/${id}`);
  if (loading) return <Loading label="Chargement de l’exécution" />;
  if (error) return <ErrorNote message={error.message} onRetry={reload} />;
  if (!r) return null;
  const st = RUN_STATUS[r.status];
  return (
    <article className="max-w-4xl">
      <Link href="/executions" className="text-sm text-lagoon underline underline-offset-2">Retour au registre</Link>
      <h1 className="font-display mt-4 text-3xl font-semibold">{r.title}</h1>
      <p className="mt-2 flex flex-wrap items-center gap-3 text-sm text-kelp">
        <StatusPill tone={st?.tone ?? "muted"}>{st?.label ?? r.status}</StatusPill>
        <span>Type {r.kind}</span>
        <span>Lancée par {r.started_by_email ?? TRIGGER_LABELS[r.trigger] ?? r.trigger}</span>
      </p>

      <dl className="mt-8 grid gap-x-8 gap-y-4 text-sm sm:grid-cols-2">
        <div><dt className="text-kelp">Début</dt><dd>{formatDate(r.started_at)}</dd></div>
        <div><dt className="text-kelp">Fin</dt><dd>{formatDate(r.finished_at)}</dd></div>
        <div>
          <dt className="text-kelp">Version du code</dt>
          <dd className="break-all">{r.code_version}</dd>
          {r.code_version.includes("+") && (
            <dd className="mt-1 text-xs text-n-prevision">
              Le code contenait des modifications non enregistrées dans Git : cette exécution n’est pas exactement reproductible.
            </dd>
          )}
        </div>
        <div>
          <dt className="text-kelp">Environnement</dt>
          <dd>
            Python {r.environment.python},{" "}
            {Object.entries(r.environment.packages ?? {}).map(([k, v]) => `${k} ${v}`).join(", ")}
          </dd>
        </div>
      </dl>

      {r.error && (
        <section className="mt-8">
          <h2 className="font-display text-xl font-semibold">Erreur</h2>
          <pre className="mt-2 overflow-x-auto whitespace-pre-wrap rounded-md border border-alert/50 p-4 text-sm text-alert">{r.error}</pre>
        </section>
      )}

      <section className="mt-8">
        <h2 className="font-display text-xl font-semibold">Données d’entrée</h2>
        {r.inputs.length === 0 ? (
          <p className="mt-2 text-sm text-kelp">Aucune entrée enregistrée.</p>
        ) : (
          <div className="mt-3 overflow-x-auto rounded-md border border-shelf">
            <table className="w-full min-w-[40rem] text-left text-sm">
              <thead className="bg-deep/60 text-kelp">
                <tr>
                  <th scope="col" className="px-4 py-2 font-medium">Fichier</th>
                  <th scope="col" className="px-4 py-2 font-medium">Source</th>
                  <th scope="col" className="px-4 py-2 font-medium">Empreinte SHA-256</th>
                </tr>
              </thead>
              <tbody>
                {r.inputs.map((i) => (
                  <tr key={i.ref} className="border-t border-shelf/70">
                    <td className="px-4 py-2.5">{i.ref}</td>
                    <td className="px-4 py-2.5 text-kelp">{String(i.source_dataset ?? "—")}{i.source_version ? ` v${String(i.source_version)}` : ""}</td>
                    <td className="px-4 py-2.5 font-mono text-xs text-kelp" title={i.sha256 ?? ""}>{i.sha256 ? `${i.sha256.slice(0, 20)}…` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="mt-8 grid gap-8 md:grid-cols-2">
        <div>
          <h2 className="font-display text-xl font-semibold">Paramètres</h2>
          <pre className="mt-2 overflow-x-auto rounded-md bg-deep/60 p-4 text-xs">{JSON.stringify(r.params, null, 2)}</pre>
        </div>
        <div>
          <h2 className="font-display text-xl font-semibold">Résultats</h2>
          <pre className="mt-2 overflow-x-auto rounded-md bg-deep/60 p-4 text-xs">{JSON.stringify(r.outputs, null, 2)}</pre>
        </div>
      </section>

      <section className="mt-8">
        <h2 className="font-display text-xl font-semibold">Journal</h2>
        <pre className="mt-2 overflow-x-auto whitespace-pre-wrap rounded-md bg-deep/60 p-4 text-xs">{r.log || "Journal vide."}</pre>
      </section>
    </article>
  );
}

function RunList() {
  const { data, error, loading, reload } = useApi<RunPage>("/runs?limit=100");
  return (
    <>
      <PageTitle
        title="Registre des exécutions"
        intro="Chaque traitement est enregistré avec la version du code, l’environnement, les paramètres et l’empreinte de chaque fichier d’entrée. C’est ce qui permet de vérifier et de reproduire un résultat."
      />
      {loading && <Loading />}
      {error && <ErrorNote message={error.message} onRetry={reload} />}
      {data && data.items.length === 0 && <p className="text-kelp">Aucune exécution enregistrée pour l’instant.</p>}
      {data && data.items.length > 0 && (
        <div className="overflow-x-auto rounded-md border border-shelf">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <thead className="bg-deep/60 text-kelp">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-medium">Exécution</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Statut</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Début</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Lancée depuis</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Code</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((r) => (
                <tr key={r.id} className="border-t border-shelf/70">
                  <td className="px-4 py-3">
                    <Link href={`/executions?id=${r.id}`} className="font-medium hover:text-lagoon">{r.title}</Link>
                    <p className="text-xs text-kelp">{r.kind}</p>
                  </td>
                  <td className="px-4 py-3"><StatusPill tone={RUN_STATUS[r.status]?.tone ?? "muted"}>{RUN_STATUS[r.status]?.label ?? r.status}</StatusPill></td>
                  <td className="px-4 py-3 text-kelp">{formatDate(r.started_at)}</td>
                  <td className="px-4 py-3 text-kelp">{r.started_by_email ?? TRIGGER_LABELS[r.trigger] ?? r.trigger}</td>
                  <td className="px-4 py-3 text-xs text-kelp">{r.code_version.split("+")[0]}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="border-t border-shelf/70 px-4 py-2 text-xs text-kelp">{data.total} exécution(s) au total</p>
        </div>
      )}
    </>
  );
}

function Router() {
  const id = useSearchParams().get("id");
  return id ? <RunDetail id={id} /> : <RunList />;
}

function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <Router />
    </Suspense>
  );
}

export default function Guarded() {
  return <LoginRequired what="Le registre des exécutions"><Page /></LoginRequired>;
}
