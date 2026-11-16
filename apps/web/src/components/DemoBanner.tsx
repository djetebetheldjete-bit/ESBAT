/** Bandeau de la version de démonstration gratuite (variable NEXT_PUBLIC_DEMO fixée à la construction). */
export default function DemoBanner() {
  if (process.env.NEXT_PUBLIC_DEMO !== "1") return null;
  return (
    <div role="note" className="relative z-50 border-b border-n-prevision/40 bg-[#1d1606] px-4 py-2 text-center text-xs text-n-prevision">
      Version de démonstration gratuite : la base de données sera supprimée par l’hébergeur au bout de 30 jours, le dépôt de fichiers est désactivé et le site se met en veille sans visite. Les données consultées restent réelles.
    </div>
  );
}
