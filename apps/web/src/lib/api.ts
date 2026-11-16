// Client de l'API TAXONOMIA. Le jeton d'accès vit uniquement en mémoire (jamais dans
// localStorage) ; le jeton de rafraîchissement est un cookie httpOnly inaccessible au JavaScript.

export type Role = "admin" | "chercheur" | "taxonomiste" | "etudiant" | "visiteur";

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Administrateur",
  chercheur: "Chercheur",
  taxonomiste: "Taxonomiste",
  etudiant: "Étudiant",
  visiteur: "Visiteur",
};

/** Rôles autorisés à importer depuis les bases externes et à déposer des fichiers. */
export const IMPORT_ROLES: Role[] = ["admin", "chercheur", "taxonomiste"];
export const CURATOR_ROLES: Role[] = ["admin", "taxonomiste"];

export interface User {
  id: string;
  email: string;
  full_name: string;
  organization: string | null;
  role: Role;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface TokenResponse {
  access_token: string;
  expires_in: number;
  user: User;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public problems: string[] = [],
  ) {
    super(message);
  }
}

let accessToken: string | null = null;
let refreshing: Promise<TokenResponse | null> | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}

async function parseError(res: Response): Promise<ApiError> {
  let message = `Erreur ${res.status}`;
  let problems: string[] = [];
  try {
    const body = await res.json();
    const d = body.detail;
    if (typeof d === "string") message = d;
    else if (d?.message) {
      message = d.message;
      problems = d.problems ?? [];
    } else if (Array.isArray(d)) {
      message = "Certains champs sont invalides";
      problems = d.map((e: { msg: string }) => e.msg);
    }
  } catch {
    if (res.status >= 500) message = "Le serveur TAXONOMIA ne répond pas correctement. Réessayez dans un instant.";
  }
  return new ApiError(res.status, message, problems);
}

export function refreshSession(): Promise<TokenResponse | null> {
  if (!refreshing) {
    refreshing = fetch("/api/auth/refresh", { method: "POST", credentials: "same-origin" })
      .then(async (res) => {
        if (!res.ok) {
          accessToken = null;
          return null;
        }
        const data = (await res.json()) as TokenResponse;
        accessToken = data.access_token;
        return data;
      })
      .catch(() => null)
      .finally(() => {
        refreshing = null;
      });
  }
  return refreshing;
}

export async function api<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { ...init, headers, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "Connexion au serveur impossible. Vérifiez votre réseau.");
  }
  if (res.status === 401 && retry && !path.startsWith("/auth/")) {
    const renewed = await refreshSession();
    if (renewed) return api<T>(path, init, false);
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Téléchargement authentifié d'un fichier (le jeton n'est jamais placé dans une URL). */
export async function downloadFile(path: string, fallbackName: string, retry = true): Promise<void> {
  const headers = new Headers();
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const res = await fetch(`/api${path}`, { headers, credentials: "same-origin" });
  if (res.status === 401 && retry && (await refreshSession())) return downloadFile(path, fallbackName, false);
  if (!res.ok) throw await parseError(res);
  const disposition = res.headers.get("content-disposition") ?? "";
  const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Contenu authentifié d'un fichier, pour l'afficher (image, vidéo) sans placer le jeton dans une URL. */
export async function fetchBlob(path: string, retry = true): Promise<Blob> {
  const headers = new Headers();
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const res = await fetch(`/api${path}`, { headers, credentials: "same-origin" });
  if (res.status === 401 && retry && (await refreshSession())) return fetchBlob(path, false);
  if (!res.ok) throw await parseError(res);
  return res.blob();
}

export function formatDate(iso: string | null | undefined, withTime = true): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "medium",
    ...(withTime ? { timeStyle: "short" } : {}),
    timeZone: "UTC",
  }).format(new Date(iso)) + (withTime ? " UTC" : "");
}
