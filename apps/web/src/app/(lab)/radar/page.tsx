"use client";

import Link from "next/link";
import { useState } from "react";
import { RadarLadder, ResultBadge } from "@/components/evidence";
import LoginRequired from "@/components/LoginRequired";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";
import { api, ApiError, formatDate } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

interface Dossier {
  id: string;
  ref: string;
  observation_id: string;
  observation_ref: string;
  observation_title: string;
  observation_author_id: string | null;
  reasons: string[];
  checks: { key: string; label: string; result: string; detail: string }[];
  level: string;
  level_reason: string;
  run_id: string | null;
  review: { status: string; note: string; by: string | null; at: string } | null;
  updated_at: string;
}

const REVIEW: Record<string, string> = { explique: "Expliqué par une cause ordinaire", a_approfondir: "À approfondir", confirme: "Écart confirmé à la relecture" };

function Review({ d, onDone }: { d: Dossier; onDone: () => void }) {
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError(null);
    try {
      await api(`/radar/${d.id}/review`, { method: "POST", body: JSON.stringify({ status: f.get("status"), note: f.get("note") }) });
      onDone();
    } catch (err) {
      setError((err as ApiError).message);
    }
  }
  return (
    <form onSubmit={submit} className="mt-4 flex flex-wrap items-end gap-3 text-sm">
      <label>
        <span className="mb-1 block text-kelp">Conclusion de la relecture</span>
        <select name="status" className="field">
          <option value="explique">{REVIEW.explique}</option>
          <option value="a_approfondir">{REVIEW.a_approfondir}</option>
          {d.level === "N2" && <option value="confirme">{REVIEW.confirme}</option>}
        </select>
      </label>
      <label className="min-w-72 flex-1">
        <span className="mb-1 block text-kelp">Justification</span>
        <input name="note" required minLength={10} maxLength={3000} className="field" />
      </label>
      <button className="btn btn-quiet">Enregistrer la relecture</button>
      {error && <p className="w-full text-alert" role="alert">{error}</p>}
    </form>
  );
}

function RadarList() {
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<{ items: Dossier[]; total: number; rule: string }>("/radar");
  const canReview = user && ["admin", "chercheur", "taxonomiste"].includes(user.role);
  return (
    <>
      <PageTitle title="Unknown Life Radar" intro="Les observations que les références publiées n’expliquent pas. Chaque dossier teste d’abord les explications ordinaires : qualité de la séquence, pseudogène, références insuffisantes, variation au sein de l’espèce.">
        {data && <p className="mt-3 border-l-2 border-ocean pl-3 text-sm">{data.rule}</p>}
      </PageTitle>
      {loading && !data && <Loading />}
      {error && <ErrorNote message={error.message} onRetry={reload} />}
      {data && data.total === 0 && (
        <p className="rounded-md border border-dashed border-shelf px-4 py-8 text-sm text-kelp">
          Aucune observation signalée. Le radar s’alimente des analyses Multi-Sense : une observation est signalée quand sa séquence reste sous 97 % d’identité avec toutes les références comparées, ou quand elle se situe hors de la répartition publiée de tous les candidats.
        </p>
      )}
      <div className="space-y-8">
        {data?.items.map((d) => (
          <article key={d.id} className="rounded-md border border-shelf p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="text-xs text-kelp">{d.ref}, mis à jour le {formatDate(d.updated_at)}</p>
                <h2 className="font-display text-xl"><Link href={`/multisense/observation?id=${d.observation_id}`} className="hover:text-lagoon">{d.observation_ref} : {d.observation_title}</Link></h2>
              </div>
              <RadarLadder level={d.level} />
            </div>
            <ul className="mt-3 list-disc pl-5 text-sm">{d.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
            <p className="mt-2 text-sm text-kelp">{d.level_reason}</p>
            <table className="mt-4 w-full text-sm">
              <caption className="sr-only">Explications testées</caption>
              <tbody>
                {d.checks.map((c) => (
                  <tr key={c.key} className="border-t border-shelf/60 align-top">
                    <th scope="row" className="py-2 pr-3 text-left font-normal">{c.label}</th>
                    <td className="w-36 py-2 pr-3"><ResultBadge result={c.result} /></td>
                    <td className="py-2 text-kelp">{c.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {d.review ? (
              <p className="mt-4 text-sm"><span className="text-kelp">Relecture{d.review.by ? ` de ${d.review.by}` : ""}, {formatDate(d.review.at)} :</span> {REVIEW[d.review.status]}. {d.review.note}</p>
            ) : canReview && user?.id !== d.observation_author_id ? (
              <Review d={d} onDone={reload} />
            ) : canReview ? (
              <p className="mt-4 text-sm text-kelp">Vous êtes l’auteur de cette observation : la relecture revient à une autre personne.</p>
            ) : (
              <p className="mt-4 text-sm text-kelp">En attente de relecture par un chercheur ou un taxonomiste.</p>
            )}
          </article>
        ))}
      </div>
    </>
  );
}

export default function RadarPage() {
  return <LoginRequired what="L’Unknown Life Radar"><RadarList /></LoginRequired>;
}
