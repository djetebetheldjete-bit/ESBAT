/** Mode visiteur choisi sur la page d'accueil : mémorisé pour l'onglet en cours seulement. */
const KEY = "taxonomia.visiteur";

export function isVisitor(): boolean {
  try {
    return sessionStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

export function enterAsVisitor(): void {
  try {
    sessionStorage.setItem(KEY, "1");
  } catch {
    /* stockage indisponible : le visiteur repassera par l'accueil */
  }
}

export function leaveVisitor(): void {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    /* rien à faire */
  }
}
