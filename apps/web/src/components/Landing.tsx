"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import DeepVehicle, { Medusa, PARTS } from "@/components/DeepVehicle";
import { Logo } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { enterAsVisitor } from "@/lib/visitor";

/** Neige marine : positions pseudo-aléatoires déterministes (identiques au serveur et au navigateur). */
let seed = 20261116;
const rnd = () => {
  seed = (seed * 1103515245 + 12345) % 2147483648;
  return Math.round((seed / 2147483648) * 1000) / 1000;
};
const SNOW = Array.from({ length: 70 }, () => ({
  left: rnd() * 100, top: rnd() * 100, size: 1 + rnd() * 2.4, delay: -Math.round(rnd() * 30), dur: 22 + Math.round(rnd() * 26), o: 0.25 + rnd() * 0.5,
}));

const STEPS = [
  { module: "Multi-Sense", text: "Une observation arrive avec ses photos, sa séquence ADN, sa position, sa profondeur et ses mesures. Chaque ligne de preuve est confrontée aux espèces candidates." },
  { module: "Unknown Life Radar", text: "Si rien ne correspond, les explications ordinaires sont testées d’abord : erreur de séquençage, pseudogène, références manquantes, variation au sein de l’espèce." },
  { module: "Species Difference", text: "L’organisme est comparé aux espèces les plus proches : classification, milieu, répartition, profondeurs, divergence génétique." },
  { module: "Evolutionary Intelligence", text: "Un arbre de distances situe l’observation parmi les séquences publiées et vérifie que chaque espèce forme un groupe cohérent." },
  { module: "Hypothesis Generator", text: "Les hypothèses possibles sont posées avec leurs preuves pour et contre, les données manquantes et le protocole pour trancher." },
  { module: "Evidence Vault", text: "Tout est conservé dans un dossier permanent : fichiers originaux, analyses, résultats, décisions, références, relecture par un pair." },
];

const RULES = [
  ["Ne jamais inventer une espèce.", "Un nom n’apparaît que s’il vient de WoRMS ou d’une identification validée par un taxonomiste."],
  ["Ne jamais présenter une hypothèse comme une découverte.", "Une espèce nouvelle n’existe qu’après description formelle publiée. La plateforme ne l’annonce jamais."],
  ["Ne jamais inventer un résultat génétique ou une mesure.", "Quand une donnée manque, elle est affichée comme manquante, jamais complétée."],
  ["Toujours citer la source et garder l’original.", "Chaque chiffre renvoie à la base qui l’a fourni ; chaque fichier est conservé sous son empreinte."],
  ["Protéger les espèces menacées.", "Leurs positions sont floutées pour le public et réservées aux chercheurs et taxonomistes."],
  ["Garder l’humain aux commandes.", "Aucune commande robotique dangereuse sans autorisation humaine et sécurité indépendante."],
];

const PHASES = [
  { n: 1, title: "Fondations", text: "Comptes, catalogue WoRMS et OBIS, tableau de bord, registre des exécutions.", done: true },
  { n: 2, title: "Identifier", text: "Multi-Sense, Unknown Life Radar, Species Difference, séquences GenBank et BOLD.", done: true },
  { n: 3, title: "Comprendre et prouver", text: "Arbres génétiques, hypothèses, Evidence Vault, rapports relus.", done: true },
  { n: 4, title: "Planifier les missions", text: "Ocean Mission Planner et passerelle logicielle vers TAXONOMIA DEEP.", done: false },
  { n: 5, title: "Prototype physique", text: "Construction et essais du véhicule, d’abord en bassin.", done: false },
];

const SOURCES = [
  { name: "WoRMS", what: "Registre mondial des espèces marines : noms acceptés, synonymes, classification.", url: "https://www.marinespecies.org" },
  { name: "OBIS", what: "Système d’information sur la biodiversité océanique : occurrences datées et localisées.", url: "https://obis.org" },
  { name: "GBIF", what: "Infrastructure mondiale d’information sur la biodiversité : occurrences complémentaires.", url: "https://www.gbif.org" },
  { name: "NCBI GenBank", what: "Séquences ADN publiées et recherche BLAST.", url: "https://www.ncbi.nlm.nih.gov/genbank/" },
  { name: "BOLD Systems", what: "Codes-barres ADN de référence, groupés en BIN.", url: "https://boldsystems.org" },
  { name: "FathomNet", what: "Images sous-marines annotées par des experts.", url: "https://fathomnet.org" },
];

function Zone({ name, range }: { name: string; range: string }) {
  return (
    <div className="lg:sticky lg:top-10">
      <div className="flex items-center gap-3 lg:block">
        <span className="block h-px w-8 bg-lagoon/60 lg:mb-3 lg:w-12" aria-hidden="true" />
        <p className="text-sm text-lagoon">{name}</p>
      </div>
      <p className="mt-0.5 text-sm text-kelp lg:mt-1">{range}</p>
    </div>
  );
}

function Access({ compact = false }: { compact?: boolean }) {
  const { user, ready } = useAuth();
  const router = useRouter();
  if (!ready) return <div className="h-40" aria-hidden="true" />;
  if (user)
    return (
      <div className="flex flex-wrap items-center gap-4">
        <Link href="/tableau-de-bord" className="btn btn-primary px-6 py-3 text-base">Ouvrir le laboratoire</Link>
        <span className="text-sm text-kelp">Connecté : {user.full_name}</span>
      </div>
    );
  return (
    <div className={compact ? "" : "max-w-xl rounded-xl border border-shelf/80 bg-abyss/70 p-5 backdrop-blur-sm"}>
      {!compact && <p className="mb-4 text-sm text-kelp">Pour entrer dans le laboratoire, choisissez :</p>}
      <div className="flex flex-wrap gap-3">
        <Link href="/inscription" className="btn btn-primary px-6 py-3 text-base">Créer un compte</Link>
        <Link href="/connexion" className="btn btn-quiet px-6 py-3 text-base">Se connecter</Link>
      </div>
      <button
        onClick={() => { enterAsVisitor(); router.push("/tableau-de-bord"); }}
        className="mt-4 text-left text-sm text-lagoon underline decoration-lagoon/40 underline-offset-4 hover:decoration-lagoon"
      >
        Entrer en visiteur
      </button>
      <p className="mt-1 text-xs text-kelp">Lecture du catalogue public et de la carte, sans compte. Les positions des espèces sensibles restent floutées ; soumettre une observation demande un compte.</p>
    </div>
  );
}

export default function Landing() {
  return (
    <div className="landing overflow-x-clip">
      {/* Surface : 0 m */}
      <section className="relative isolate min-h-dvh overflow-hidden">
        <div className="absolute inset-0 -z-20 bg-[linear-gradient(180deg,#123049_0%,#0c1b2a_38%,#0a0d13_100%)]" />
        <div className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_70%_45%_at_60%_-5%,rgba(124,196,255,0.28),transparent_70%)]" />
        <div className="snow -z-10" aria-hidden="true">
          {SNOW.map((s, i) => (
            <span key={i} style={{ left: `${s.left}%`, top: `${s.top}%`, width: s.size, height: s.size, opacity: s.o, animationDelay: `${s.delay}s`, animationDuration: `${s.dur}s` }} />
          ))}
        </div>

        <header className="mx-auto flex max-w-7xl items-center justify-between px-5 pt-6 md:px-10">
          <Logo />
          <Link href="/connexion" className="text-sm text-kelp underline-offset-4 hover:text-foam hover:underline">Se connecter</Link>
        </header>

        <div className="mx-auto grid max-w-7xl gap-6 px-5 pb-16 pt-12 md:px-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] lg:items-center lg:pt-16">
          <div className="relative z-10">
            <h1 className="font-display text-[clamp(2.6rem,5.4vw,4.5rem)] leading-[0.98] tracking-[-0.03em]">
              Identifier la vie marine, preuve après preuve.
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-foam/85">
              TAXONOMIA AI croise images, ADN, morphologie et répartition avec les bases scientifiques mondiales pour identifier
              les organismes marins, repérer ceux qui ne ressemblent à rien de connu et préparer leur étude. Demain, elle guidera
              TAXONOMIA DEEP, un sous-marin autonome de recherche taxonomique.
            </p>
            <div className="mt-9"><Access /></div>
          </div>

          <figure className="relative -mr-5 pb-28 md:-mr-10 lg:-mr-8 lg:pb-36">
            <div className="origin-left lg:-rotate-3 lg:scale-[1.04]">
              <div className="hero-vehicle"><DeepVehicle className="w-full drop-shadow-[0_30px_40px_rgba(0,0,0,0.55)]" /></div>
            </div>
            <Medusa className="hero-medusa absolute bottom-[6%] left-[-2%] w-[11%] lg:bottom-[10%]" />
            <figcaption className="absolute bottom-0 right-5 max-w-sm text-right text-xs text-kelp md:right-10 lg:right-8">
              TAXONOMIA DEEP, vue d’artiste. Prototype non construit : conception en phase 4, construction en phase 5.
            </figcaption>
          </figure>
        </div>
      </section>

      {/* Épipélagique */}
      <section className="mx-auto grid max-w-7xl gap-8 px-5 py-24 md:px-10 lg:grid-cols-[12rem_1fr]">
        <Zone name="Zone épipélagique" range="0 à 200 m" />
        <div>
          <h2 className="font-display max-w-3xl text-[clamp(1.9rem,3.6vw,2.9rem)] leading-tight">Du spécimen au dossier de preuves</h2>
          <p className="mt-3 max-w-2xl text-kelp">Six modules, dans l’ordre où un chercheur les utilise.</p>
          <ol className="mt-12 grid gap-x-10 gap-y-10 md:grid-cols-2 xl:grid-cols-3">
            {STEPS.map((s, i) => (
              <li key={s.module} className="relative border-t border-shelf pt-5">
                <span className="font-display absolute -top-3.5 left-0 bg-abyss pr-3 text-sm text-ocean">{i + 1}</span>
                <h3 className="font-display text-xl">{s.module}</h3>
                <p className="mt-2 leading-relaxed text-foam/80">{s.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* Mésopélagique */}
      <section className="bg-[#080b10]">
        <div className="mx-auto grid max-w-7xl gap-8 px-5 py-24 md:px-10 lg:grid-cols-[12rem_1fr]">
          <Zone name="Zone mésopélagique" range="200 à 1 000 m" />
          <div>
            <h2 className="font-display max-w-3xl text-[clamp(1.9rem,3.6vw,2.9rem)] leading-tight">Ce que la plateforme s’interdit</h2>
            <p className="mt-3 max-w-2xl text-kelp">Ces règles sont écrites dans le code et vérifiées par les tests, pas seulement dans une charte.</p>
            <dl className="mt-12 grid gap-x-12 gap-y-8 md:grid-cols-2">
              {RULES.map(([title, text]) => (
                <div key={title} className="border-l-2 border-ocean/70 pl-5">
                  <dt className="font-display text-lg">{title}</dt>
                  <dd className="mt-1.5 leading-relaxed text-foam/75">{text}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
      </section>

      {/* Bathypélagique : TAXONOMIA DEEP */}
      <section className="bg-[#06080c]">
        <div className="mx-auto grid max-w-7xl gap-8 px-5 py-24 md:px-10 lg:grid-cols-[12rem_1fr]">
          <Zone name="Zone bathypélagique" range="1 000 à 4 000 m" />
          <div>
            <h2 className="font-display max-w-3xl text-[clamp(1.9rem,3.6vw,2.9rem)] leading-tight">TAXONOMIA DEEP, le sous-marin guidé par la plateforme</h2>
            <p className="mt-3 max-w-3xl leading-relaxed text-foam/80">
              Un véhicule autonome qui ira observer, filmer et prélever là où les plongeurs ne vont pas. La plateforme préparera ses
              missions à partir des lacunes du catalogue et des observations du radar ; à son retour, ses images, échantillons et
              mesures entreront dans Multi-Sense et l’Evidence Vault avec leur provenance.
            </p>
            <div className="mt-10">
              <figure className="rounded-xl border border-shelf/70 bg-[radial-gradient(ellipse_at_45%_45%,#122236,transparent_70%)] px-4 py-8 md:px-14 md:py-14">
                <DeepVehicle annotated className="w-full" />
                <figcaption className="mt-4 text-xs text-kelp">Vue d’artiste annotée. Les choix techniques seront arrêtés et justifiés en phase 4.</figcaption>
              </figure>
              <ol className="mt-8 grid gap-x-10 gap-y-5 md:grid-cols-2 xl:grid-cols-3">
                {PARTS.map((p, i) => (
                  <li key={p.key} className="grid grid-cols-[1.75rem_1fr] gap-3">
                    <span className="grid h-7 w-7 place-items-center rounded-full border border-lagoon/70 text-sm">{i + 1}</span>
                    <span><span className="font-medium">{p.label}</span><span className="block text-sm leading-relaxed text-kelp">{p.detail}</span></span>
                  </li>
                ))}
              </ol>
            </div>

            <h3 className="font-display mt-20 text-2xl">Feuille de route</h3>
            <ol className="mt-6 grid gap-px overflow-hidden rounded-xl border border-shelf/70 bg-shelf/70 md:grid-cols-5">
              {PHASES.map((p) => (
                <li key={p.n} className={`bg-[#06080c] p-5 ${p.done ? "" : "text-foam/70"}`}>
                  <p className={`text-sm ${p.done ? "text-lagoon" : "text-planned"}`}>Phase {p.n} · {p.done ? "réalisée" : "à venir"}</p>
                  <p className="font-display mt-2 text-lg">{p.title}</p>
                  <p className="mt-1.5 text-sm leading-relaxed text-kelp">{p.text}</p>
                </li>
              ))}
            </ol>
            <p className="mt-3 text-xs text-kelp">Phases réalisées : logiciel écrit et testé ; les connexions aux bases externes restent à confirmer sur le serveur de production.</p>
          </div>
        </div>
      </section>

      {/* Abyssopélagique : sources */}
      <section className="bg-[#040508]">
        <div className="mx-auto grid max-w-7xl gap-8 px-5 py-24 md:px-10 lg:grid-cols-[12rem_1fr]">
          <Zone name="Zone abyssopélagique" range="4 000 à 6 000 m" />
          <div>
            <h2 className="font-display max-w-3xl text-[clamp(1.9rem,3.6vw,2.9rem)] leading-tight">Des données réelles, citées à chaque fois</h2>
            <p className="mt-3 max-w-2xl text-kelp">La plateforme ne contient aucune donnée inventée : elle interroge les bases de référence de la communauté scientifique.</p>
            <ul className="mt-10 grid gap-x-10 gap-y-6 md:grid-cols-2 xl:grid-cols-3">
              {SOURCES.map((s) => (
                <li key={s.name} className="border-t border-shelf pt-4">
                  <a href={s.url} target="_blank" rel="noreferrer" className="font-display text-lg text-lagoon underline-offset-4 hover:underline">{s.name}</a>
                  <p className="mt-1 text-sm leading-relaxed text-foam/75">{s.what}</p>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* Hadale */}
      <section className="bg-[#020304]">
        <div className="mx-auto grid max-w-7xl gap-8 px-5 pb-16 pt-24 md:px-10 lg:grid-cols-[12rem_1fr]">
          <Zone name="Zone hadale" range="6 000 à 11 000 m" />
          <div>
            <h2 className="font-display max-w-3xl text-[clamp(1.9rem,3.6vw,2.9rem)] leading-tight">Une grande partie des espèces marines reste à décrire.</h2>
            <p className="mt-3 max-w-2xl text-kelp">Entre un tiers et deux tiers selon les estimations d’Appeltans et al. (2012, <i>Current Biology</i>). Chaque observation documentée rapproche une description.</p>
            <div className="mt-8"><Access compact /></div>
          </div>
        </div>
        <footer className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 border-t border-shelf/60 px-5 py-8 text-xs text-kelp md:px-10">
          <Logo />
          <span>Données : WoRMS, OBIS, GBIF, NCBI, BOLD, FathomNet, selon leurs licences respectives.</span>
        </footer>
      </section>
    </div>
  );
}
