"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Loading, Logo } from "@/components/ui";
import { ROLE_LABELS } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CURRENT_PHASE, NAV } from "@/lib/nav";
import { isVisitor, leaveVisitor } from "@/lib/visitor";

function isActive(href: string, path: string, m: string | null) {
  if (href.startsWith("/module?m=")) return path === "/module" && m === href.split("=")[1];
  if (href === "/") return path === "/";
  return path === href || path.startsWith(href + "/");
}

function Sidebar({ onNavigate }: { onNavigate: () => void }) {
  const { user, ready, logout } = useAuth();
  const router = useRouter();
  const path = usePathname();
  const m = useSearchParams().get("m");
  return (
    <nav aria-label="Navigation principale" className="flex h-full flex-col gap-5 overflow-y-auto px-3 pb-6 pt-5">
      <div className="px-3"><Logo href="/tableau-de-bord" /></div>
      <ul className="space-y-0.5">
        {NAV.filter((n) => !n.adminOnly || user?.role === "admin").map((n) => {
          const active = isActive(n.href, path, m);
          return (
            <li key={n.key}>
              <Link
                href={n.href}
                onClick={onNavigate}
                aria-current={active ? "page" : undefined}
                className={`flex items-baseline justify-between gap-2 rounded-md px-3 py-1.5 text-sm ${
                  active ? "bg-shelf text-foam shadow-[inset_2px_0_0_var(--color-ocean)]" : "text-kelp hover:bg-deep hover:text-foam"
                }`}
              >
                <span>{n.label}</span>
                {n.phase > CURRENT_PHASE && <span className="shrink-0 whitespace-nowrap text-[11px] text-kelp/70">phase {n.phase}</span>}
              </Link>
            </li>
          );
        })}
      </ul>
      <div className="mt-auto border-t border-shelf px-3 pt-4 text-sm">
        {!ready ? null : user ? (
          <>
            <p className="truncate font-medium">{user.full_name}</p>
            <p className="text-xs text-kelp">{ROLE_LABELS[user.role]}</p>
            <button
              className="mt-3 text-kelp underline underline-offset-2 hover:text-foam"
              onClick={async () => {
                await logout();
                router.replace("/");
              }}
            >
              Se déconnecter
            </button>
          </>
        ) : (
          <>
            <p className="font-medium">Mode visiteur</p>
            <p className="mt-1 text-xs text-kelp">Consultation des données publiques. Les coordonnées des espèces sensibles sont floutées.</p>
            <Link href="/inscription" className="btn btn-primary mt-3 w-full py-2">Créer un compte</Link>
            <Link href="/connexion" className="mt-2 block text-center text-kelp underline underline-offset-2 hover:text-foam">Se connecter</Link>
            <button className="mt-2 block w-full text-center text-xs text-kelp underline underline-offset-2 hover:text-foam" onClick={() => { leaveVisitor(); router.replace("/"); }}>Quitter le mode visiteur</button>
          </>
        )}
      </div>
    </nav>
  );
}

/** Accès au laboratoire : compte connecté, ou mode visiteur choisi sur la page d'accueil. */
function useGate() {
  const { user, ready } = useAuth();
  const router = useRouter();
  const [allowed, setAllowed] = useState(false);
  useEffect(() => {
    if (!ready) return;
    if (user || isVisitor()) setAllowed(true);
    else router.replace("/");
  }, [ready, user, router]);
  return allowed;
}

export default function LabLayout({ children }: { children: React.ReactNode }) {
  const allowed = useGate();
  const [open, setOpen] = useState(false);
  if (!allowed) return <main className="grid min-h-dvh place-items-center"><Loading label="Ouverture du laboratoire" /></main>;
  const close = () => setOpen(false);
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_1fr]">
      <aside className="sticky top-0 hidden h-dvh border-r border-shelf/70 bg-abyss lg:block">
        <Suspense><Sidebar onNavigate={close} /></Suspense>
      </aside>
      <div className="flex items-center justify-between border-b border-shelf/70 px-4 py-3 lg:hidden">
        <Logo href="/tableau-de-bord" />
        <button className="btn btn-quiet py-1.5" aria-expanded={open} aria-controls="menu-mobile" onClick={() => setOpen((o) => !o)}>
          {open ? "Fermer" : "Menu"}
        </button>
      </div>
      {open && (
        <div id="menu-mobile" className="fixed inset-x-0 bottom-0 top-[57px] z-40 bg-abyss lg:hidden">
          <Suspense><Sidebar onNavigate={close} /></Suspense>
        </div>
      )}
      <main className="min-w-0 px-5 py-8 md:px-10 md:py-10">
        <div className="mx-auto max-w-6xl">{children}</div>
      </main>
    </div>
  );
}
