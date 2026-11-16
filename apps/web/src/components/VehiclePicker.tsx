"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ErrorNote, Loading } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

/** Choix du véhicule pour les pages du poste de pilotage et de santé ; état vide honnête sans véhicule. */
export default function VehiclePicker({ what, children }: { what: string; children: (vid: string) => React.ReactNode }) {
  const id = useSearchParams().get("id");
  const router = useRouter();
  const path = usePathname();
  const { user } = useAuth();
  const member = user?.role !== "visiteur";
  const vehicles = useApi<{ id: string; name: string }[]>(member ? "/deep/vehicles" : null);
  if (!member) return <p className="text-sm text-kelp">{what} est réservé aux membres.</p>;
  if (!vehicles.data) return vehicles.error ? <ErrorNote message={vehicles.error.message} /> : <Loading />;
  if (vehicles.data.length === 0) return (
    <div className="rounded-md border border-dashed border-shelf px-5 py-10 text-sm">
      <p>Aucun véhicule enregistré : il n’y a rien à afficher, et rien n’est simulé.</p>
      <p className="mt-2 text-kelp">Quand le prototype TAXONOMIA DEEP (ou un véhicule partenaire) sera prêt, un administrateur l’enregistre dans <Link href="/deep" className="text-lagoon underline underline-offset-2">TAXONOMIA DEEP</Link> et crée sa clé de passerelle. Le véhicule transmet alors ses données ici.</p>
    </div>
  );
  const current = id ?? vehicles.data[0].id;
  return (
    <>
      {vehicles.data.length > 1 && (
        <label className="mb-4 block text-sm"><span className="mb-1 block text-kelp">Véhicule</span>
          <select className="field w-72" value={current} onChange={(e) => router.replace(`${path}?id=${e.target.value}`)}>{vehicles.data.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
      )}
      {children(current)}
    </>
  );
}
