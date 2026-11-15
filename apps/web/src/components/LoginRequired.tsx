"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { Loading } from "./ui";

/** Affiche le contenu seulement pour un utilisateur connecté ; sinon une invitation à se connecter. */
export default function LoginRequired({ children, what = "Cette page" }: { children: React.ReactNode; what?: string }) {
  const { user, ready } = useAuth();
  if (!ready) return <Loading label="Vérification de la session" />;
  if (!user)
    return (
      <p className="text-sm text-kelp">
        {what} demande une connexion.{" "}
        <Link href="/connexion" className="text-lagoon underline underline-offset-2">Se connecter</Link>
      </p>
    );
  return <>{children}</>;
}
