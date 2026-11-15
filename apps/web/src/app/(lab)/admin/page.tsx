"use client";

import LoginRequired from "@/components/LoginRequired";
import { useState } from "react";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import { api, ApiError, formatDate, ROLE_LABELS, type Role, type User } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

interface UserPage { items: User[]; total: number; page: number; page_size: number }
interface AuditEntry { id: string; created_at: string; actor_email: string | null; action: string; target: string | null; ip: string | null }
interface SourceStatus { key: string; name: string; url: string; connected: boolean; phase: number; credentials: string[]; configured: boolean; note: string }

const ACTION_LABELS: Record<string, string> = {
  "auth.login": "Connexion",
  "auth.login_failed": "Échec de connexion",
  "auth.login_inactive": "Connexion refusée (compte désactivé)",
  "auth.logout": "Déconnexion",
  "auth.refresh_reuse": "Réutilisation suspecte d’une session",
  "user.register": "Inscription",
  "user.profile_update": "Profil modifié",
  "user.password_change": "Mot de passe changé",
  "admin.user_update": "Compte modifié par un administrateur",
  "taxon.import": "Fiche WoRMS importée",
  "taxon.sensitivity": "Protection d’une espèce modifiée",
  "file.upload": "Fichier déposé",
};

function Users() {
  const { user: me } = useAuth();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const { data, error, loading, reload } = useApi<UserPage>(`/admin/users?page_size=100${query ? `&q=${encodeURIComponent(query)}` : ""}`);
  const [rowError, setRowError] = useState<string | null>(null);

  async function update(u: User, patch: Partial<Pick<User, "role" | "is_active">>) {
    setRowError(null);
    try {
      await api(`/admin/users/${u.id}`, { method: "PATCH", body: JSON.stringify(patch) });
      reload();
    } catch (e) {
      setRowError(`${u.email} : ${(e as ApiError).message}`);
    }
  }

  return (
    <section aria-labelledby="users">
      <h2 id="users" className="font-display text-xl font-semibold">Utilisateurs</h2>
      <form className="mt-3 flex max-w-md gap-2" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }} role="search">
        <label className="sr-only" htmlFor="user-search">Rechercher un utilisateur</label>
        <input id="user-search" className="field" placeholder="Nom, adresse ou organisation" value={q} onChange={(e) => setQ(e.target.value)} />
        <button className="btn btn-quiet">Rechercher</button>
      </form>
      {rowError && <div className="mt-3"><ErrorNote message={rowError} /></div>}
      {loading && <div className="mt-3"><Loading /></div>}
      {error && <div className="mt-3"><ErrorNote message={error.message} onRetry={reload} /></div>}
      {data && (
        <div className="mt-4 overflow-x-auto rounded-md border border-shelf">
          <table className="w-full min-w-[48rem] text-left text-sm">
            <thead className="bg-deep/60 text-kelp">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-medium">Utilisateur</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Rôle</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Statut</th>
                <th scope="col" className="px-4 py-2.5 font-medium">Dernière connexion</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((u) => {
                const self = u.id === me?.id;
                return (
                  <tr key={u.id} className="border-t border-shelf/70">
                    <td className="px-4 py-3">
                      <p className="font-medium">{u.full_name}{self && <span className="text-kelp"> (vous)</span>}</p>
                      <p className="text-xs text-kelp">{u.email}{u.organization ? `, ${u.organization}` : ""}</p>
                    </td>
                    <td className="px-4 py-3">
                      <label className="sr-only" htmlFor={`role-${u.id}`}>Rôle de {u.full_name}</label>
                      <select id={`role-${u.id}`} className="field py-1.5" value={u.role} disabled={self}
                        onChange={(e) => update(u, { role: e.target.value as Role })}>
                        {Object.entries(ROLE_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                      </select>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        <StatusPill tone={u.is_active ? "ok" : "muted"}>{u.is_active ? "Actif" : "Désactivé"}</StatusPill>
                        {!self && (
                          <button className="text-xs text-kelp underline underline-offset-2 hover:text-foam" onClick={() => update(u, { is_active: !u.is_active })}>
                            {u.is_active ? "Désactiver" : "Réactiver"}
                          </button>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-kelp">{formatDate(u.last_login_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="border-t border-shelf/70 px-4 py-2 text-xs text-kelp">{data.total} compte(s)</p>
        </div>
      )}
    </section>
  );
}

function Sources() {
  const { data, error, loading, reload } = useApi<SourceStatus[]>("/admin/sources");
  return (
    <section aria-labelledby="sources">
      <h2 id="sources" className="font-display text-xl font-semibold">Sources de données</h2>
      <p className="mt-1 max-w-2xl text-sm text-kelp">
        Les identifiants se configurent uniquement dans le fichier <code>.env</code> du serveur. Ils ne sont jamais affichés ni envoyés au navigateur.
      </p>
      {loading && <div className="mt-3"><Loading /></div>}
      {error && <div className="mt-3"><ErrorNote message={error.message} onRetry={reload} /></div>}
      <ul className="mt-4 divide-y divide-shelf/70 rounded-md border border-shelf">
        {data?.map((s) => (
          <li key={s.key} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3 text-sm">
            <div className="max-w-xl">
              <a href={s.url} target="_blank" rel="noreferrer" className="font-medium hover:text-lagoon">{s.name}</a>
              <p className="text-xs text-kelp">{s.note}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              {s.connected ? <StatusPill tone="ok">Connecteur écrit</StatusPill> : <StatusPill tone="muted">Prévue en phase {s.phase}</StatusPill>}
              {s.credentials.length > 0 && (
                <StatusPill tone={s.configured ? "ok" : "wait"}>{s.configured ? "Identifiants configurés" : `À configurer : ${s.credentials.join(", ")}`}</StatusPill>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Audit() {
  const { data, error, loading, reload } = useApi<AuditEntry[]>("/admin/audit?limit=50");
  return (
    <section aria-labelledby="audit">
      <div className="flex items-baseline justify-between">
        <h2 id="audit" className="font-display text-xl font-semibold">Journal d’audit</h2>
        <button className="text-sm text-lagoon underline underline-offset-2" onClick={reload}>Actualiser</button>
      </div>
      {loading && <div className="mt-3"><Loading /></div>}
      {error && <div className="mt-3"><ErrorNote message={error.message} onRetry={reload} /></div>}
      <ul className="mt-4 divide-y divide-shelf/70 rounded-md border border-shelf text-sm">
        {data?.map((a) => (
          <li key={a.id} className="flex flex-wrap justify-between gap-2 px-4 py-2.5">
            <span>
              <span className={a.action.includes("failed") || a.action.includes("reuse") ? "text-alert" : ""}>{ACTION_LABELS[a.action] ?? a.action}</span>
              <span className="text-kelp">{a.target ? `, ${a.target}` : ""}{a.actor_email && a.actor_email !== a.target ? `, par ${a.actor_email}` : ""}</span>
            </span>
            <span className="text-kelp">{formatDate(a.created_at)}{a.ip ? `, ${a.ip}` : ""}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function AdminPage() {
  const { user } = useAuth();
  if (user?.role !== "admin")
    return <ErrorNote message="Cette page est réservée aux administrateurs." />;
  return (
    <>
      <PageTitle title="Administration" intro="Comptes et rôles, état des sources, journal des actions sensibles." />
      <div className="space-y-12">
        <Users />
        <Sources />
        <Audit />
      </div>
    </>
  );
}

export default function Guarded() {
  return <LoginRequired what="L’administration"><AdminPage /></LoginRequired>;
}
