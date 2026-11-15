export interface Run {
  id: string;
  kind: string;
  title: string;
  status: string;
  trigger: string;
  started_by_email: string | null;
  code_version: string;
  app_version: string;
  environment: { python?: string; packages?: Record<string, string> };
  params: Record<string, unknown>;
  inputs: { ref: string; sha256: string | null; size?: number; nature?: string | null; [k: string]: unknown }[];
  outputs: Record<string, unknown>;
  log: string;
  error: string | null;
  replay_of: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface RunPage {
  items: Run[];
  total: number;
}

export const RUN_STATUS: Record<string, { label: string; tone: "ok" | "wait" | "fail" }> = {
  en_attente: { label: "En attente", tone: "wait" },
  reussie: { label: "Réussie", tone: "ok" },
  en_cours: { label: "En cours", tone: "wait" },
  echouee: { label: "Échouée", tone: "fail" },
};

export const TRIGGER_LABELS: Record<string, string> = {
  api: "Interface",
  cli: "Ligne de commande",
  planificateur: "Planificateur",
};
