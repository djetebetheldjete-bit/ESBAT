export interface Indicator {
  value: number | null;
  planned_phase?: number;
  module?: string;
}

export interface SourceState {
  key: string;
  name: string;
  provider: string;
  role: string;
  url: string;
  docs_url: string;
  terms: string;
  phase: number;
  connected: boolean;
  state: "ok" | "erreur" | "jamais_appelee" | "prevue";
  state_label: string;
  last_success_at: string | null;
  last_error_at: string | null;
  last_error: string | null;
  calls_24h: number;
  successful_calls_24h: number;
}

export interface Dashboard {
  generated_at: string;
  indicators: Record<"taxa" | "accepted_species" | "occurrences" | "files" | "candidates" | "observations" | "reference_sequences" | "dossiers" | "missions" | "samples", Indicator>;
  distribution: { cell_degrees: number; cells: { lon: number; lat: number; count: number }[]; note: string };
  activity: { id: string; kind: string; kind_label: string; title: string; status: string; started_at: string; finished_at: string | null }[];
  alerts: { level: "erreur" | "attention"; text: string; detail: string | null; run_id?: string; at: string | null }[];
  sources: SourceState[];
}

export interface TaxonSummary {
  id: string;
  aphia_id: number;
  scientific_name: string;
  authority: string | null;
  rank: string | null;
  status: string | null;
  valid_name: string | null;
  valid_aphia_id: number | null;
  class_name: string | null;
  family: string | null;
  sensitive: boolean;
  occurrences: number | null;
  vernacular: string | null;
}

export interface TaxonDetail extends TaxonSummary {
  unaccept_reason: string | null;
  valid_authority: string | null;
  valid_taxon: { id: string; scientific_name: string } | null;
  kingdom: string | null;
  phylum: string | null;
  order_name: string | null;
  genus: string | null;
  classification: { aphia_id: number; rank: string; name: string }[];
  synonyms: { aphia_id: number; name: string; authority: string | null; status: string | null; reason: string | null }[];
  vernaculars: { name: string; language: string | null }[];
  habitat: { marine: boolean | null; brackish: boolean | null; freshwater: boolean | null; terrestrial: boolean | null };
  is_extinct: boolean | null;
  sensitive_reason: string | null;
  precise_coordinates: boolean;
  obis_total_records: number | null;
  occurrence_stats: {
    depth_min_m: number | null;
    depth_max_m: number | null;
    year_min: number | null;
    year_max: number | null;
    datasets: { id: string; title: string | null; records: number }[];
  };
  last_occurrence_import: { run_id: string; status: string; started_at: string; outputs: Record<string, unknown>; error: string | null } | null;
  provenance: {
    worms: { url: string | null; lsid: string | null; citation: string | null; modified: string | null; fetched_at: string; sha256: string | null; run_id: string | null };
    obis: { url: string; citation: string };
  };
  limits: string[];
}

export interface WormsResult {
  aphia_id: number;
  scientific_name: string;
  authority: string | null;
  rank: string | null;
  status: string | null;
  valid_aphia_id: number | null;
  valid_name: string | null;
  family: string | null;
  class_name: string | null;
  is_marine: boolean | null;
  is_extinct: boolean | null;
  url: string | null;
  in_catalog: boolean;
}

export const STATUS_FR: Record<string, string> = {
  accepted: "nom accepté",
  unaccepted: "nom non accepté",
  "nomen dubium": "nomen dubium",
  "taxon inquirendum": "taxon inquirendum",
  "temporary name": "nom provisoire",
  "interim unpublished": "nom provisoire non publié",
  uncertain: "statut incertain",
  "alternate representation": "représentation alternative",
};

export function fmtInt(n: number | null | undefined): string {
  return n == null ? "—" : n.toLocaleString("fr-FR");
}

export interface ObsSummary {
  id: string;
  ref: string;
  title: string;
  status: string;
  status_label: string;
  observed_on: string | null;
  latitude: number | null;
  longitude: number | null;
  depth_m: number | null;
  proposed: { id: string; name: string } | null;
  identified: { id: string; name: string } | null;
  has_sequence: boolean;
  files: number;
  created_at: string;
}
