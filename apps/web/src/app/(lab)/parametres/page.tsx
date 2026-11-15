"use client";

import LoginRequired from "@/components/LoginRequired";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { PageTitle } from "@/components/ui";
import { api, ApiError, formatDate, ROLE_LABELS, setAccessToken, type User } from "@/lib/api";
import { useAuth } from "@/lib/auth";

function Feedback({ ok, error }: { ok: string | null; error: ApiError | null }) {
  if (ok) return <p role="status" className="text-sm text-lagoon">{ok}</p>;
  if (error)
    return (
      <div role="alert" className="text-sm text-alert">
        {error.message}
        {error.problems.length > 0 && <ul className="list-disc pl-5">{error.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      </div>
    );
  return null;
}

function AccountPage() {
  const { user, setUser, logout } = useAuth();
  const router = useRouter();
  const [profileMsg, setProfileMsg] = useState<string | null>(null);
  const [profileErr, setProfileErr] = useState<ApiError | null>(null);
  const [pwErr, setPwErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState<"profile" | "pw" | null>(null);
  if (!user) return null;

  async function saveProfile(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy("profile");
    setProfileMsg(null);
    setProfileErr(null);
    try {
      const u = await api<User>("/auth/me", {
        method: "PATCH",
        body: JSON.stringify({ full_name: f.get("full_name"), organization: f.get("organization") || null }),
      });
      setUser(u);
      setProfileMsg("Profil enregistré.");
    } catch (err) {
      setProfileErr(err as ApiError);
    } finally {
      setBusy(null);
    }
  }

  async function changePassword(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    if (f.get("new_password") !== f.get("confirm")) {
      setPwErr(new ApiError(400, "Les deux nouveaux mots de passe ne correspondent pas."));
      return;
    }
    setBusy("pw");
    setPwErr(null);
    try {
      await api("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: f.get("current_password"), new_password: f.get("new_password") }),
      });
      // Toutes les sessions sont fermées par le serveur : on se reconnecte.
      setAccessToken(null);
      await logout().catch(() => undefined);
      router.push("/connexion");
    } catch (err) {
      setPwErr(err as ApiError);
      setBusy(null);
    }
  }

  return (
    <>
      <PageTitle title="Paramètres" intro="Votre profil, votre mot de passe, et le registre de toutes les exécutions du laboratoire.">
        <p className="mt-3 text-sm"><Link href="/executions" className="text-lagoon underline underline-offset-2">Registre des exécutions</Link> : chaque import, avec ses sources, ses empreintes et son journal.</p>
      </PageTitle>
      <div className="grid max-w-4xl gap-10 lg:grid-cols-2">
        <section aria-labelledby="profil">
          <h2 id="profil" className="font-display text-xl font-semibold">Profil</h2>
          <dl className="mt-3 space-y-1 text-sm text-kelp">
            <div>Adresse : <span className="text-foam">{user.email}</span></div>
            <div>Rôle : <span className="text-foam">{ROLE_LABELS[user.role]}</span> (attribué par un administrateur)</div>
            <div>Compte créé le {formatDate(user.created_at, false)}</div>
          </dl>
          <form onSubmit={saveProfile} className="mt-5 space-y-4">
            <label className="block">
              <span className="mb-1.5 block text-sm">Nom complet</span>
              <input name="full_name" defaultValue={user.full_name} required minLength={2} maxLength={200} className="field" />
            </label>
            <label className="block">
              <span className="mb-1.5 block text-sm">Organisation</span>
              <input name="organization" defaultValue={user.organization ?? ""} maxLength={200} className="field" />
            </label>
            <Feedback ok={profileMsg} error={profileErr} />
            <button className="btn btn-primary" disabled={busy !== null}>{busy === "profile" ? "Enregistrement…" : "Enregistrer le profil"}</button>
          </form>
        </section>

        <section aria-labelledby="mdp">
          <h2 id="mdp" className="font-display text-xl font-semibold">Mot de passe</h2>
          <p className="mt-3 text-sm text-kelp">Le changement ferme toutes vos sessions, sur tous vos appareils.</p>
          <form onSubmit={changePassword} className="mt-5 space-y-4">
            <label className="block">
              <span className="mb-1.5 block text-sm">Mot de passe actuel</span>
              <input name="current_password" type="password" required autoComplete="current-password" className="field" />
            </label>
            <label className="block">
              <span className="mb-1.5 block text-sm">Nouveau mot de passe</span>
              <input name="new_password" type="password" required minLength={12} autoComplete="new-password" className="field" />
            </label>
            <label className="block">
              <span className="mb-1.5 block text-sm">Confirmer le nouveau mot de passe</span>
              <input name="confirm" type="password" required minLength={12} autoComplete="new-password" className="field" />
            </label>
            <Feedback ok={null} error={pwErr} />
            <button className="btn btn-quiet" disabled={busy !== null}>{busy === "pw" ? "Modification…" : "Changer le mot de passe"}</button>
          </form>
        </section>
      </div>
    </>
  );
}

export default function Guarded() {
  return <LoginRequired what="Les paramètres du compte"><AccountPage /></LoginRequired>;
}
