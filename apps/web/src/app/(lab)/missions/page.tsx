"use client";

import type { FeatureCollection } from "geojson";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo } from "react";
import LoginRequired from "@/components/LoginRequired";
import MissionForm from "@/components/MissionForm";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import WorldMap from "@/components/WorldMap";
import { formatDate } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { MISSION_TONE as TONE } from "@/lib/missions";

interface Row { id: string; ref: string; title: string; status: string; status_label: string; min_depth_m: number; max_depth_m: number; start_date: string | null; created_by: string | null; area: GeoJSON.Feature }


function Missions() {
  const { user } = useAuth();
  const router = useRouter();
  const member = user?.role !== "visiteur";
  const list = useApi<Row[]>(member ? "/missions" : null);
  const areas = useMemo<FeatureCollection>(() => ({ type: "FeatureCollection", features: list.data?.map((m) => m.area) ?? [] }), [list.data]);
  const none: FeatureCollection = useMemo(() => ({ type: "FeatureCollection", features: [] }), []);
  if (!member) return <p className="text-sm text-kelp">Les missions contiennent des positions précises : elles sont réservées aux membres.</p>;
  return (
    <>
      {list.loading && !list.data && <Loading />}
      {list.error && <ErrorNote message={list.error.message} onRetry={list.reload} />}
      {list.data && list.data.length === 0 && <p className="text-sm text-kelp">Aucune mission préparée pour l’instant.</p>}
      {list.data && list.data.length > 0 && (
        <>
          <WorldMap points={none} areas={areas} height={360} label="Zones des missions" />
          <ul className="mt-6 divide-y divide-shelf/70 border-y border-shelf/70 text-sm">
            {list.data.map((m) => (
              <li key={m.id}>
                <Link href={`/missions/mission?id=${m.id}`} className="flex flex-wrap items-baseline justify-between gap-3 py-3 hover:bg-deep/50">
                  <span><span className="text-kelp">{m.ref}</span> {m.title}
                    <span className="block text-xs text-kelp">{m.min_depth_m} à {m.max_depth_m} m{m.start_date ? `, à partir du ${formatDate(m.start_date, false)}` : ""} · {m.created_by}</span></span>
                  <StatusPill tone={TONE[m.status]}>{m.status_label}</StatusPill>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
      <details className="mt-8">
        <summary className="cursor-pointer text-lagoon">Préparer une mission</summary>
        <div className="mt-4"><MissionForm path="/missions" method="POST" submitLabel="Créer le brouillon" onSaved={(m) => router.push(`/missions/mission?id=${m.id}`)} /></div>
      </details>
    </>
  );
}

export default function MissionsPage() {
  return (
    <>
      <PageTitle title="Ocean Mission Planner" intro="Préparer une mission d’exploration à partir de ce que le catalogue sait déjà de la zone : occurrences publiées, cellules sans données, espèces ciblées, observations à revoir. Une mission est approuvée par une autre personne, puis chaque contrôle avant plongée est signé." />
      <LoginRequired what="L’Ocean Mission Planner"><Missions /></LoginRequired>
    </>
  );
}
