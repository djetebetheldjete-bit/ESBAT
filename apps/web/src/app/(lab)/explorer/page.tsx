"use client";

import type { FeatureCollection } from "geojson";
import { useMemo, useState } from "react";
import Link from "next/link";
import { ErrorNote, Loading, PageTitle } from "@/components/ui";
import WorldMap from "@/components/WorldMap";
import { useApi } from "@/lib/hooks";
import { fmtInt, type TaxonSummary } from "@/lib/types";

interface Grid { cell_degrees: number; cells: { lon: number; lat: number; count: number; taxa: number }[]; limits: string[] }

export default function ExplorerPage() {
  const [cell, setCell] = useState(5);
  const [taxon, setTaxon] = useState("");
  const grid = useApi<Grid>(`/occurrences/grid?cell=${cell}${taxon ? `&taxon_id=${taxon}` : ""}`);
  const taxa = useApi<{ items: TaxonSummary[] }>("/taxa?page_size=100");
  const points = useMemo<FeatureCollection>(
    () => ({
      type: "FeatureCollection",
      features: (grid.data?.cells ?? []).map((c) => ({
        type: "Feature",
        geometry: { type: "Point", coordinates: [c.lon + cell / 2, c.lat + cell / 2] },
        properties: { ...c },
      })),
    }),
    [grid.data, cell],
  );
  const total = grid.data?.cells.reduce((a, c) => a + c.count, 0) ?? 0;

  return (
    <>
      <PageTitle title="Ocean Explorer" intro="Où le catalogue a des occurrences, et où il n’en a pas. Une zone vide signale un manque de données publiées, pas une absence d’espèces.">
        <p className="mt-3"><Link href="/missions" className="text-lagoon underline underline-offset-2">Ocean Mission Planner</Link> : préparer une mission dans une zone peu documentée.</p>
      </PageTitle>
      <div className="flex flex-wrap items-end gap-4 text-sm">
        <label>
          <span className="mb-1 block text-kelp">Taille des cellules</span>
          <select className="field w-36" value={cell} onChange={(e) => setCell(Number(e.target.value))}>
            {[2, 5, 10].map((c) => <option key={c} value={c}>{c}°</option>)}
          </select>
        </label>
        <label className="min-w-64">
          <span className="mb-1 block text-kelp">Taxon</span>
          <select className="field" value={taxon} onChange={(e) => setTaxon(e.target.value)}>
            <option value="">Tout le catalogue</option>
            {taxa.data?.items.map((t) => <option key={t.id} value={t.id}>{t.scientific_name}</option>)}
          </select>
        </label>
        {grid.data && <p className="pb-2 text-kelp">{fmtInt(total)} occurrence(s) dans {fmtInt(grid.data.cells.length)} cellule(s)</p>}
      </div>
      <div className="mt-5">
        {grid.loading && !grid.data && <Loading />}
        {grid.error && <ErrorNote message={grid.error.message} onRetry={grid.reload} />}
        {grid.data && grid.data.cells.length === 0 && (
          <p className="rounded-md border border-dashed border-shelf px-4 py-10 text-center text-sm text-kelp">
            Aucune occurrence enregistrée. Importez des espèces et leurs occurrences depuis le catalogue.
          </p>
        )}
        {grid.data && grid.data.cells.length > 0 && (
          <WorldMap
            points={points}
            weight="count"
            height={520}
            fit={Boolean(taxon)}
            label="Occurrences du catalogue par cellule"
            popup={(p) => `<b>${Number(p.count).toLocaleString("fr-FR")}</b> occurrence(s), ${p.taxa} taxon(s)<br><span style="color:#8d98ab">${p.lon}° à ${Number(p.lon) + cell}° E, ${p.lat}° à ${Number(p.lat) + cell}° N</span>`}
          />
        )}
        {grid.data && <ul className="mt-4 list-disc space-y-1 pl-5 text-xs text-kelp">{grid.data.limits.map((l) => <li key={l}>{l}</li>)}</ul>}
      </div>
    </>
  );
}
