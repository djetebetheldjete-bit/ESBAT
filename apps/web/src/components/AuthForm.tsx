"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { leaveVisitor } from "@/lib/visitor";
import { Logo } from "./ui";

export default function AuthForm({ mode }: { mode: "login" | "register" }) {
  const { login, register } = useAuth();
  const router = useRouter();
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const isLogin = mode === "login";

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    try {
      if (isLogin) {
        await login(String(f.get("email")), String(f.get("password")));
      } else {
        await register({
          email: String(f.get("email")),
          password: String(f.get("password")),
          full_name: String(f.get("full_name")),
          organization: String(f.get("organization") || "") || undefined,
        });
      }
      leaveVisitor();
      router.push("/tableau-de-bord");
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "Erreur inattendue"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-5 py-12">
      <Logo />
      <h1 className="font-display mt-10 text-3xl font-semibold">{isLogin ? "Se connecter" : "Créer un compte"}</h1>
      <p className="mt-2 text-kelp">
        {isLogin
          ? "Accédez à votre espace de recherche."
          : "Votre compte démarre avec le rôle Visiteur. Un administrateur peut ensuite vous attribuer le rôle d’étudiant, de taxonomiste ou de chercheur."}
      </p>

      <form onSubmit={onSubmit} className="mt-8 space-y-5" noValidate={false}>
        {!isLogin && (
          <>
            <label className="block">
              <span className="mb-1.5 block text-sm">Nom complet</span>
              <input name="full_name" required minLength={2} maxLength={200} autoComplete="name" className="field" />
            </label>
            <label className="block">
              <span className="mb-1.5 block text-sm">
                Organisation <span className="text-kelp">(facultatif)</span>
              </span>
              <input name="organization" maxLength={200} autoComplete="organization" className="field" />
            </label>
          </>
        )}
        <label className="block">
          <span className="mb-1.5 block text-sm">Adresse e-mail</span>
          <input name="email" type="email" required autoComplete="email" className="field" />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-sm">Mot de passe</span>
          <input
            name="password"
            type="password"
            required
            minLength={isLogin ? 1 : 12}
            autoComplete={isLogin ? "current-password" : "new-password"}
            className="field"
            aria-describedby={isLogin ? undefined : "pw-help"}
          />
          {!isLogin && (
            <span id="pw-help" className="mt-1.5 block text-xs text-kelp">
              Au moins 12 caractères, avec 3 types parmi minuscules, majuscules, chiffres et symboles.
            </span>
          )}
        </label>

        {error && (
          <div role="alert" className="rounded-md border border-alert/50 bg-alert/5 px-4 py-3 text-sm text-alert">
            {error.message}
            {error.problems.length > 0 && (
              <ul className="mt-1 list-disc pl-5">
                {error.problems.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        <button type="submit" disabled={busy} className="btn btn-primary w-full">
          {busy ? "Un instant…" : isLogin ? "Se connecter" : "Créer mon compte"}
        </button>
      </form>

      <p className="mt-6 text-sm text-kelp">
        {isLogin ? (
          <>
            Pas encore de compte ? <Link href="/inscription" className="text-lagoon underline underline-offset-2">Créer un compte</Link>
          </>
        ) : (
          <>
            Déjà inscrit ? <Link href="/connexion" className="text-lagoon underline underline-offset-2">Se connecter</Link>
          </>
        )}
      </p>
      <Link href="/" className="mt-10 text-sm text-kelp underline underline-offset-2">Retour à l’accueil</Link>
    </main>
  );
}
