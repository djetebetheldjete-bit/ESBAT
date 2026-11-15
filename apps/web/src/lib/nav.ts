/** Barre latérale : l'ordre demandé dans le cahier des charges, plus le catalogue de la phase 1. */
export interface NavItem {
  key: string;
  label: string;
  href: string;
  phase: number;
  adminOnly?: boolean;
}

export const NAV: NavItem[] = [
  { key: "dashboard", label: "Dashboard", href: "/", phase: 1 },
  { key: "catalogue", label: "Catalogue", href: "/catalogue", phase: 1 },
  { key: "multi-sense", label: "Multi-Sense", href: "/module?m=multi-sense", phase: 2 },
  { key: "unknown-radar", label: "Unknown Life Radar", href: "/module?m=unknown-radar", phase: 2 },
  { key: "species-difference", label: "Species Difference", href: "/module?m=species-difference", phase: 2 },
  { key: "evolutionary", label: "Evolutionary Intelligence", href: "/module?m=evolutionary", phase: 3 },
  { key: "hypotheses", label: "Hypothesis Generator", href: "/module?m=hypotheses", phase: 3 },
  { key: "ocean-explorer", label: "Ocean Explorer", href: "/explorer", phase: 1 },
  { key: "lab", label: "Scientific Laboratory", href: "/module?m=lab", phase: 3 },
  { key: "vault", label: "Evidence Vault", href: "/vault", phase: 3 },
  { key: "deep", label: "TAXONOMIA DEEP", href: "/module?m=deep", phase: 4 },
  { key: "admin", label: "Administration", href: "/admin", phase: 1, adminOnly: true },
  { key: "settings", label: "Paramètres", href: "/parametres", phase: 1 },
];
