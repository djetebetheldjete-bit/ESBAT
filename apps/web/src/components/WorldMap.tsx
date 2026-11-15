"use client";

import type { FeatureCollection } from "geojson";
import type { Map as MlMap } from "maplibre-gl";
import { useEffect, useRef } from "react";

/** Carte du monde sans serveur de tuiles : terres émergées Natural Earth (domaine public, paquet world-atlas)
 *  et une couche de points. `weight` (facultatif) dimensionne les cercles, pour des comptages par cellule. */
export default function WorldMap({
  points,
  weight,
  popup,
  height = 420,
  label,
  fit = true,
}: {
  points: FeatureCollection;
  weight?: string;
  popup?: (props: Record<string, unknown>) => string;
  height?: number;
  label: string;
  fit?: boolean;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const popupRef = useRef(popup);
  popupRef.current = popup;

  useEffect(() => {
    let disposed = false;
    (async () => {
      const [maplibre, topo, landTopo] = await Promise.all([
        import("maplibre-gl"),
        import("topojson-client"),
        import("world-atlas/land-50m.json"),
      ]);
      if (disposed || !el.current) return;
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const t = (landTopo as any).default ?? landTopo;
      const land = unwrapAntimeridian(topo.feature(t, t.objects.land) as unknown as FeatureCollection);
      const m = new maplibre.Map({
        container: el.current,
        style: {
          version: 8,
          sources: { land: { type: "geojson", data: land as never, attribution: "Natural Earth" } },
          layers: [
            { id: "sea", type: "background", paint: { "background-color": "#061a33" } },
            { id: "land", type: "fill", source: "land", paint: { "fill-color": "#16263b" } },
          ],
        },
        center: [0, 15],
        zoom: 0.6,
        attributionControl: { compact: true },
        renderWorldCopies: false,
      });
      m.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
      m.on("load", () => {
        m.addSource("pts", { type: "geojson", data: points });
        m.addLayer({
          id: "pts",
          type: "circle",
          source: "pts",
          paint: {
            "circle-color": "#2fe0ee",
            "circle-opacity": 0.75,
            "circle-stroke-color": "#020b18",
            "circle-stroke-width": 0.8,
            "circle-radius": weight
              ? ["interpolate", ["linear"], ["sqrt", ["get", weight]], 1, 4, 30, 22, 100, 34]
              : ["interpolate", ["linear"], ["zoom"], 0, 2.5, 6, 5],
          },
        });
        m.on("click", "pts", (e) => {
          const f = e.features?.[0];
          if (!f || !popupRef.current) return;
          new maplibre.Popup({ className: "tx-popup", maxWidth: "300px" })
            .setLngLat(e.lngLat)
            .setHTML(popupRef.current(f.properties as Record<string, unknown>))
            .addTo(m);
        });
        m.on("mouseenter", "pts", () => (m.getCanvas().style.cursor = "pointer"));
        m.on("mouseleave", "pts", () => (m.getCanvas().style.cursor = ""));
        if (fit) fitTo(m, points);
      });
      map.current = m;
    })();
    return () => {
      disposed = true;
      map.current?.remove();
      map.current = null;
    };
    // la carte est créée une fois ; les points sont mis à jour par l'effet suivant
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const m = map.current;
    const src = m?.getSource("pts") as { setData?: (d: FeatureCollection) => void } | undefined;
    if (m && src?.setData) {
      src.setData(points);
      if (fit) fitTo(m, points);
    }
  }, [points, fit]);

  return <div ref={el} style={{ height }} className="w-full overflow-hidden rounded-md border border-shelf" role="region" aria-label={label} />;
}

/** Les contours qui traversent l'antiméridien (Russie orientale, Fidji) sont recollés d'un seul côté :
 *  sinon un segment parcourt toute la largeur de la carte. */
function unwrapAntimeridian(fc: FeatureCollection | { type: "Feature"; geometry: GeoJSON.Geometry }): FeatureCollection {
  const feats = "features" in fc ? fc.features : [fc as GeoJSON.Feature];
  const fixRing = (ring: number[][]) => {
    const crosses = ring.some((p, i) => i > 0 && Math.abs(p[0] - ring[i - 1][0]) > 180);
    return crosses ? ring.map(([x, y]) => [x < -90 ? x + 360 : x, y]) : ring;
  };
  return {
    type: "FeatureCollection",
    features: feats.map((f) => {
      const g = f.geometry;
      if (g.type === "Polygon") return { ...f, geometry: { ...g, coordinates: g.coordinates.map(fixRing) } };
      if (g.type === "MultiPolygon") return { ...f, geometry: { ...g, coordinates: g.coordinates.map((p) => p.map(fixRing)) } };
      return f;
    }),
  };
}

function fitTo(m: MlMap, fc: FeatureCollection) {
  const coords = fc.features
    .map((f) => (f.geometry.type === "Point" ? (f.geometry.coordinates as [number, number]) : null))
    .filter((c): c is [number, number] => c !== null);
  if (coords.length === 0) return;
  const xs = coords.map((c) => c[0]);
  const ys = coords.map((c) => c[1]);
  const pad = 2;
  m.fitBounds(
    [
      [Math.max(-180, Math.min(...xs) - pad), Math.max(-85, Math.min(...ys) - pad)],
      [Math.min(180, Math.max(...xs) + pad), Math.min(85, Math.max(...ys) + pad)],
    ],
    { padding: 30, maxZoom: 6, duration: 0 },
  );
}

export function escapeHtml(s: unknown): string {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}
