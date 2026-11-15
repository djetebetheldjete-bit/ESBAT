import Link from "next/link";

export function Logo({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="flex items-center gap-2.5" aria-label="TAXONOMIA AI, tableau de bord">
      {/* Cladogramme : une racine, deux lignées, quatre branches */}
      <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
        <path d="M4 14h6M10 7v14M10 7h6M10 21h6M16 4v6M16 18v6M16 4h7M16 10h7M16 18h7M16 24h7"
          fill="none" stroke="#7cc4ff" strokeWidth="1.6" strokeLinecap="round" />
        <circle cx="23" cy="10" r="2.2" fill="#ff6a2b" />
      </svg>
      <span className="font-display whitespace-nowrap text-[15px] tracking-[0.1em]">TAXONOMIA<span className="text-ocean"> AI</span></span>
    </Link>
  );
}

export const NATURE_STYLE: Record<string, { label: string; color: string }> = {
  observation: { label: "Observation réelle", color: "var(--color-n-observation)" },
  historique: { label: "Donnée historique", color: "var(--color-n-historique)" },
  interpolee: { label: "Donnée interpolée", color: "var(--color-n-interpolee)" },
  simulation: { label: "Simulation", color: "var(--color-n-simulation)" },
  prevision: { label: "Prévision", color: "var(--color-n-prevision)" },
  referentiel: { label: "Référentiel", color: "var(--color-n-referentiel)" },
  inference_ia: { label: "Proposition de l’IA", color: "var(--color-n-inference_ia)" },
};

export function NatureBadge({ nature }: { nature: string }) {
  const s = NATURE_STYLE[nature] ?? { label: nature, color: "var(--color-kelp)" };
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-shelf px-2 py-0.5 text-xs text-foam">
      <span className="h-2 w-2 rounded-full" style={{ background: s.color }} aria-hidden="true" />
      {s.label}
    </span>
  );
}

export function StatusPill({ tone, children }: { tone: "ok" | "wait" | "fail" | "muted"; children: React.ReactNode }) {
  const tones = {
    ok: "border-lagoon/50 text-lagoon",
    wait: "border-n-prevision/50 text-n-prevision",
    fail: "border-alert/60 text-alert",
    muted: "border-shelf text-kelp",
  };
  return <span className={`inline-flex rounded-full border px-2 py-0.5 text-xs ${tones[tone]}`}>{children}</span>;
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="rounded-md border border-alert/50 bg-alert/5 px-4 py-3 text-sm text-alert">
      {message}
      {onRetry && (
        <button onClick={onRetry} className="ml-3 underline underline-offset-2">
          Réessayer
        </button>
      )}
    </div>
  );
}

export function Loading({ label = "Chargement" }: { label?: string }) {
  return (
    <p className="text-sm text-kelp" aria-live="polite">
      {label}…
    </p>
  );
}

export function PageTitle({ title, intro, children }: { title: string; intro?: string; children?: React.ReactNode }) {
  return (
    <header className="mb-8 max-w-3xl">
      <h1 className="font-display text-[2rem] leading-tight">{title}</h1>
      {intro && <p className="mt-2 text-kelp">{intro}</p>}
      {children}
    </header>
  );
}

/** Nom scientifique en italique ; les rangs supérieurs au genre restent en romain (usage de la nomenclature). */
export function SciName({ name, rank, authority, className = "" }: { name: string; rank?: string | null; authority?: string | null; className?: string }) {
  const italic = !rank || ["genus", "subgenus", "species", "subspecies", "variety", "forma"].includes(rank.toLowerCase());
  return (
    <span className={className}>
      <span className={italic ? "binomial" : "font-serif"}>{name}</span>
      {authority && <span className="ml-1.5 font-sans text-[0.8em] font-normal not-italic text-kelp">{authority}</span>}
    </span>
  );
}

export function Planned({ phase, children }: { phase: number; children?: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm text-planned">
      <span className="h-1.5 w-1.5 rounded-full bg-planned" aria-hidden="true" />
      {children ?? `Module prévu en phase ${phase}`}
    </span>
  );
}
