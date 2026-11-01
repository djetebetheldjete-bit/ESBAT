-- ESBAT ASSISTANCE — schéma Supabase (stockage générique clé-valeur)
-- Une seule table couvre tous les modules : chaque enregistrement est un JSON.
create table if not exists esbat_store (
  collection text not null,
  id         text not null,
  data       jsonb not null,
  updated_at timestamptz not null default now(),
  primary key (collection, id)
);
create index if not exists esbat_store_coll_idx on esbat_store (collection);

-- L'app utilise la clé "service_role" côté serveur (variable SUPABASE_KEY).
-- Si vous préférez la clé publique + RLS, activez RLS et ajoutez vos policies.
