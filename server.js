"use strict";
/* ============================================================
   ESBAT ASSISTANCE — Le Pilote + espaces public/abonné/technicien
   App web « mode Bâtisseur » : Node zéro-dépendance, persistance
   Supabase avec repli fichier (tourne sans config). Rôles.
   ============================================================ */
const http = require("http");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");

const PORT = parseInt(process.env.PORT, 10) || 3000;
const DATA_DIR = path.join(__dirname, "data");
const PUBLIC_DIR = path.join(__dirname, "public");
try { fs.mkdirSync(DATA_DIR, { recursive: true }); } catch (e) {}

// --- Config ---
const SUPABASE_URL = (process.env.SUPABASE_URL || "").replace(/\/+$/, "");
const SUPABASE_KEY = process.env.SUPABASE_KEY || "";
const USE_DB = !!(SUPABASE_URL && SUPABASE_KEY);
const ADMIN_EMAILS = (process.env.ADMIN_EMAILS || "")
  .split(",").map(s => s.trim().toLowerCase()).filter(Boolean);
const GESTION_EMAILS = (process.env.GESTIONNAIRE_EMAILS || "")
  .split(",").map(s => s.trim().toLowerCase()).filter(Boolean);
const SESSION_COOKIE = "esbat_session";
const SESSION_MAX_MS = 30 * 24 * 3600 * 1000; // une session expire après 30 jours
const ADMIN_SETUP_CODE = process.env.ADMIN_SETUP_CODE || ""; // code exigé pour créer un compte admin/gestionnaire soi-même
const MIN_PASS = 8;
const _rl = new Map(); // anti-abus léger (mémoire)
const WA_NUMBER = process.env.WA_NUMBER || "2250747109292";

// ============================================================
// STOCKAGE GÉNÉRIQUE : table esbat_store(collection,id,data) OU fichiers
// ============================================================
async function sb(pathq, opts = {}) {
  const url = SUPABASE_URL + "/rest/v1" + pathq;
  const headers = Object.assign({
    apikey: SUPABASE_KEY, Authorization: "Bearer " + SUPABASE_KEY,
    "Content-Type": "application/json"
  }, opts.headers || {});
  const res = await fetch(url, { method: opts.method || "GET", headers, body: opts.body });
  if (!res.ok) { const t = await res.text().catch(() => ""); throw new Error("sb " + res.status + " " + t.slice(0, 200)); }
  if (opts.method === "DELETE" || (opts.headers && /return=minimal/.test(opts.headers.Prefer || ""))) return null;
  const txt = await res.text(); try { return JSON.parse(txt); } catch (e) { return null; }
}
function fileOf(coll) { return path.join(DATA_DIR, coll + ".json"); }
function loadFile(coll) { try { return JSON.parse(fs.readFileSync(fileOf(coll), "utf8")); } catch (e) { return {}; } }
function saveFile(coll, obj) { try { fs.writeFileSync(fileOf(coll), JSON.stringify(obj, null, 2)); } catch (e) {} }

async function storeAll(coll) {
  if (USE_DB) {
    try {
      const rows = await sb(`/esbat_store?collection=eq.${encodeURIComponent(coll)}&select=data&order=updated_at.asc`);
      return (rows || []).map(r => r.data).filter(Boolean);
    } catch (e) { console.error("storeAll", coll, e.message); return []; }
  }
  const o = loadFile(coll); return Object.values(o);
}
async function storeGet(coll, id) {
  if (!id) return null;
  if (USE_DB) {
    try {
      const rows = await sb(`/esbat_store?collection=eq.${encodeURIComponent(coll)}&id=eq.${encodeURIComponent(id)}&select=data`);
      return (rows && rows[0] && rows[0].data) || null;
    } catch (e) { return null; }
  }
  return loadFile(coll)[id] || null;
}
async function storeSet(coll, rec) {
  if (!rec.id) rec.id = crypto.randomUUID();
  if (USE_DB) {
    try {
      await sb(`/esbat_store?on_conflict=collection,id`, {
        method: "POST",
        headers: { Prefer: "resolution=merge-duplicates,return=minimal" },
        body: JSON.stringify([{ collection: coll, id: rec.id, data: rec, updated_at: new Date().toISOString() }])
      });
    } catch (e) { console.error("storeSet", coll, e.message); }
  } else {
    const o = loadFile(coll); o[rec.id] = rec; saveFile(coll, o);
  }
  return rec;
}
async function storeDel(coll, id) {
  if (USE_DB) { try { await sb(`/esbat_store?collection=eq.${encodeURIComponent(coll)}&id=eq.${encodeURIComponent(id)}`, { method: "DELETE" }); } catch (e) {} }
  else { const o = loadFile(coll); delete o[id]; saveFile(coll, o); }
}

// ============================================================
// AUTH
// ============================================================
function hashPass(pw, salt) { salt = salt || crypto.randomBytes(16).toString("hex"); const h = crypto.scryptSync(String(pw), salt, 64).toString("hex"); return salt + ":" + h; }
function checkPass(pw, stored) { try { const [salt, h] = String(stored).split(":"); return crypto.timingSafeEqual(Buffer.from(h, "hex"), Buffer.from(crypto.scryptSync(String(pw), salt, 64).toString("hex"), "hex")); } catch (e) { return false; } }
function normEmail(e) { return String(e || "").trim().toLowerCase(); }
function isAdmin(u) { return !!u && (u.role === "admin" || ADMIN_EMAILS.includes(normEmail(u.email))); }
function isStaff(u) { return !!u && (isAdmin(u) || u.role === "regulateur"); }
// gestionnaire des techniciens : reçoit les demandes, appelle les techniciens
function isDispatch(u) { return !!u && (isStaff(u) || u.role === "gestionnaire" || GESTION_EMAILS.includes(normEmail(u.email))); }
function isTech(u) { return !!u && u.role === "technicien"; }

async function userByEmail(email) { const all = await storeAll("users"); return all.find(u => normEmail(u.email) === normEmail(email)) || null; }
function publicUser(u) { return u ? { id: u.id, email: u.email, name: u.name, role: isAdmin(u) ? "admin" : (GESTION_EMAILS.includes(normEmail(u.email)) && u.role === "abonne" ? "gestionnaire" : u.role), phone: u.phone || null, abonneId: u.abonneId || null, technicienId: u.technicienId || null } : null; }

function parseCookies(req) { const h = req.headers.cookie || ""; const o = {}; h.split(";").forEach(p => { const i = p.indexOf("="); if (i > 0) o[p.slice(0, i).trim()] = decodeURIComponent(p.slice(i + 1).trim()); }); return o; }
async function currentUser(req) {
  const tok = parseCookies(req)[SESSION_COOKIE]; if (!tok) return null;
  const s = await storeGet("sessions", tok); if (!s) return null;
  if (!s.at || Date.now() - s.at > SESSION_MAX_MS) { await storeDel("sessions", tok); return null; }
  return await storeGet("users", s.userId);
}
function setSession(res, token, req) { const secure = req && String(req.headers["x-forwarded-proto"] || "").includes("https") ? "; Secure" : ""; res.setHeader("Set-Cookie", `${SESSION_COOKIE}=${token}; HttpOnly; Path=/; Max-Age=${SESSION_MAX_MS / 1000}; SameSite=Lax${secure}`); }

// ============================================================
// HELPERS HTTP
// ============================================================
function sendJson(res, code, obj) { res.writeHead(code, { "content-type": "application/json; charset=utf-8" }); res.end(JSON.stringify(obj)); }
function readBody(req) { return new Promise((resolve) => { let b = ""; req.on("data", c => { b += c; if (b.length > 4e6) req.destroy(); }); req.on("end", () => resolve(b)); req.on("error", () => resolve("")); }); }
async function jsonBody(req) { try { return JSON.parse((await readBody(req)) || "{}"); } catch (e) { return {}; } }
function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

const MIME = { ".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "application/javascript", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".json": "application/json", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json" };
function serveStatic(req, res, rel) {
  const safe = path.normalize(rel).replace(/^(\.\.[/\\])+/, "");
  const file = path.join(PUBLIC_DIR, safe);
  if (!file.startsWith(PUBLIC_DIR)) { res.writeHead(403); return res.end("forbidden"); }
  fs.readFile(file, (err, buf) => {
    if (err) { res.writeHead(404); return res.end("not found"); }
    res.writeHead(200, { "content-type": MIME[path.extname(file)] || "application/octet-stream" });
    res.end(buf);
  });
}

// ============================================================
// RÉFÉRENTIELS (formules, stock de départ)
// ============================================================
const FORMULES = {
  "Essentiel": { prix: 17500, preventif: "1 visite / trimestre", curatif: 2 },
  "Confort": { prix: 29500, preventif: "1 visite / mois", curatif: 4 },
  "Prestige": { prix: 53000, preventif: "1 visite / mois (multi-équipements)", curatif: 8 }
};
const METHODES = ["wave", "mtn", "moov", "orange", "bancaire", "espece", "prelevement"];
const METIERS = ["Climatisation", "Froid", "Électricité", "Plomberie", "Menuiserie", "Peinture"];
// 30 références : sac standard (12) + clim-froid (8) + plomberie (6) + menuiserie (4)
const STOCK_SEED = [
  ["SAC-01", "Ruban isolant", "sac", 30, 6, 500], ["SAC-02", "Serre-câbles (lot)", "sac", 20, 5, 800],
  ["SAC-03", "Dominos électriques", "sac", 25, 6, 300], ["SAC-04", "Téflon (rouleau)", "sac", 20, 5, 400],
  ["SAC-05", "Silicone sanitaire", "sac", 15, 4, 2500], ["SAC-06", "Visserie assortie", "sac", 40, 10, 100],
  ["SAC-07", "Chevilles assorties", "sac", 40, 10, 80], ["SAC-08", "Fusibles standards", "sac", 20, 5, 500],
  ["SAC-09", "Gaine thermo", "sac", 15, 4, 600], ["SAC-10", "Collier de serrage", "sac", 25, 6, 350],
  ["SAC-11", "Joint torique (lot)", "sac", 20, 5, 700], ["SAC-12", "Ampoule LED", "sac", 18, 5, 1200],
  ["CF-01", "Gaz R410A (charge)", "clim-froid", 8, 3, 9000], ["CF-02", "Gaz R32 (charge)", "clim-froid", 8, 3, 9500],
  ["CF-03", "Condensateur clim", "clim-froid", 10, 3, 4000], ["CF-04", "Filtre clim standard", "clim-froid", 15, 5, 2500],
  ["CF-05", "Relais de démarrage", "clim-froid", 8, 2, 3500], ["CF-06", "Thermostat froid", "clim-froid", 6, 2, 5000],
  ["CF-07", "Joint de porte frigo", "clim-froid", 6, 2, 6000], ["CF-08", "Tube de cuivre (m)", "clim-froid", 20, 5, 2200],
  ["PL-01", "Mécanisme de chasse", "plomberie", 8, 2, 7000], ["PL-02", "Flexible inox", "plomberie", 12, 3, 2500],
  ["PL-03", "Robinet d'arrêt", "plomberie", 10, 3, 3000], ["PL-04", "Joint spy / clapet", "plomberie", 15, 4, 900],
  ["PL-05", "Siphon lavabo", "plomberie", 8, 2, 2800], ["PL-06", "Résistance chauffe-eau", "plomberie", 5, 2, 12000],
  ["MN-01", "Serrure standard", "menuiserie", 6, 2, 8000], ["MN-02", "Charnière / paumelle", "menuiserie", 12, 3, 1500],
  ["MN-03", "Poignée de porte", "menuiserie", 8, 2, 4000], ["MN-04", "Verrou de sécurité", "menuiserie", 6, 2, 6500]
];

async function ensureSeed() {
  // idempotent : ne recrée que les références manquantes (utile si la base n'était pas prête au 1er démarrage)
  const have = await storeAll("stock");
  if (have.length >= STOCK_SEED.length) return;
  for (const [ref, nom, cat, qte, seuil, pu] of STOCK_SEED) {
    const id = "stk_" + ref;
    const existing = await storeGet("stock", id);
    if (!existing) await storeSet("stock", { id, ref, nom, categorie: cat, qte: 0, qteInit: qte, seuil, prixUnitaire: pu, createdAt: Date.now() });
  }
}

// ============================================================
// LOGIQUE MÉTIER — indicateurs & dashboard
// ============================================================
function moisCle(ts) { const d = new Date(ts || Date.now()); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0"); }
const DELAI_H = { urgence: 2, courante: 4 }; // heures cibles (formule Confort/Prestige)

async function computeIndicateurs() {
  const [abonnes, interventions, encais, stock, mouvements] = await Promise.all([
    storeAll("abonnes"), storeAll("interventions"), storeAll("encaissements"), storeAll("stock"), storeAll("mouvements")
  ]);
  const actifs = abonnes.filter(a => a.statut === "actif");
  const mrr = actifs.reduce((s, a) => s + (FORMULES[a.formule] ? FORMULES[a.formule].prix : (a.prix || 0)), 0);
  const nowMonth = moisCle();
  const encaisMois = encais.filter(e => moisCle(e.date) === nowMonth).reduce((s, e) => s + (e.montant || 0), 0);
  const caAnnuel = mrr * 12;
  const valeurStock = stock.reduce((s, r) => s + (r.qte || 0) * (r.prixUnitaire || 0), 0);
  const partStock = caAnnuel ? (valeurStock / caAnnuel) * 100 : 0;
  const refsSousSeuil = stock.filter(r => (r.qte || 0) <= (r.seuil || 0)).length;
  // rotation : sorties 90j annualisées / stock moyen (approx sur valeur)
  const d90 = Date.now() - 90 * 86400000;
  const sorties90 = mouvements.filter(m => m.type === "sortie" && (m.date || 0) >= d90);
  const valSorties90 = sorties90.reduce((s, m) => { const r = stock.find(x => x.id === m.refId); return s + (m.qte || 0) * (r ? r.prixUnitaire : 0); }, 0);
  const rotation = valeurStock > 0 ? (valSorties90 * (365 / 90)) / valeurStock : 0;
  const termines = interventions.filter(i => i.statut === "termine");
  const delaiTenu = termines.filter(i => interDelaiTenu(i)).length;
  const tauxDelai = termines.length ? Math.round((delaiTenu / termines.length) * 100) : 100;
  return {
    abonnesActifs: actifs.length, abonnesTotal: abonnes.length,
    mrr, caAnnuel, encaisMois,
    seuilRentabilite: 336, progressionSeuil: Math.min(100, Math.round((actifs.length / 336) * 100)),
    valeurStock, partStockCA: Math.round(partStock * 100) / 100, partStockLimite: 2,
    refsSousSeuil, rotation: Math.round(rotation * 10) / 10, rotationCible: 6,
    interventionsTotal: interventions.length,
    interventionsEnCours: interventions.filter(i => ["demande", "planifie", "en_cours"].includes(i.statut)).length,
    tauxDelaiTenu: tauxDelai
  };
}
function interDelaiTenu(i) {
  if (!i.dateFin || !i.dateDemande) return true;
  const cibleH = (i.priorite && DELAI_H[i.priorite]) ? DELAI_H[i.priorite] : 24;
  return (i.dateFin - i.dateDemande) <= cibleH * 3600000;
}

async function computeDashboard() {
  const [abonnes, interventions, stock, encais] = await Promise.all([
    storeAll("abonnes"), storeAll("interventions"), storeAll("stock"), storeAll("encaissements")
  ]);
  const aTraiter = [];
  const now = Date.now();
  // interventions en retard de délai (non terminées, au-delà de la cible)
  interventions.filter(i => ["demande", "planifie", "en_cours"].includes(i.statut)).forEach(i => {
    const cibleH = (i.priorite && DELAI_H[i.priorite]) ? DELAI_H[i.priorite] : 24;
    if (i.dateDemande && now - i.dateDemande > cibleH * 3600000) {
      const ab = abonnes.find(a => a.id === i.abonneId);
      aTraiter.push({ type: "delai", gravite: "haute", texte: `Délai dépassé — intervention ${i.metier || ""} (${ab ? ab.nom : "abonné"})`, ref: i.id });
    }
  });
  // stock bas
  stock.filter(r => (r.qte || 0) <= (r.seuil || 0)).forEach(r => {
    aTraiter.push({ type: "stock", gravite: (r.qte || 0) === 0 ? "haute" : "moyenne", texte: `Stock ${(r.qte || 0) === 0 ? "en rupture" : "bas"} — ${r.nom} (${r.qte})`, ref: r.id });
  });
  // préventif en retard
  const moisCourant = moisCle();
  abonnes.filter(a => a.statut === "actif").forEach(a => {
    const prevMois = interventions.find(i => i.abonneId === a.id && i.type === "preventive" && moisCle(i.datePlanifiee || i.dateDemande) === moisCourant);
    if ((a.formule === "Confort" || a.formule === "Prestige") && !prevMois) {
      aTraiter.push({ type: "preventif", gravite: "moyenne", texte: `Visite préventive du mois à planifier — ${a.nom}`, ref: a.id });
    }
  });
  // cotisation non encaissée ce mois
  abonnes.filter(a => a.statut === "actif").forEach(a => {
    const paye = encais.find(e => e.abonneId === a.id && e.type === "abonnement" && moisCle(e.date) === moisCourant);
    if (!paye) aTraiter.push({ type: "encaissement", gravite: "moyenne", texte: `Cotisation du mois non encaissée — ${a.nom}`, ref: a.id });
  });
  const ordre = { haute: 0, moyenne: 1, basse: 2 };
  aTraiter.sort((x, y) => ordre[x.gravite] - ordre[y.gravite]);
  return { aTraiter };
}

// ============================================================
// ROUTES
// ============================================================
const server = http.createServer(async (req, res) => {
  try {
    const u0 = new URL(req.url, "http://x");
    const p = u0.pathname;
    const m = req.method;

    if (p === "/api/health") return sendJson(res, 200, { ok: true, db: USE_DB });

    // ---- Auth ----
    if (m === "POST" && p === "/api/auth/register") return handleRegister(req, res);
    if (m === "POST" && p === "/api/auth/login") return handleLogin(req, res);
    if (m === "POST" && p === "/api/auth/logout") return handleLogout(req, res);
    if (m === "GET" && p === "/api/auth/me") { const u = await currentUser(req); return sendJson(res, 200, { user: publicUser(u) }); }

    // ---- Public : souscription ----
    if (m === "POST" && p === "/api/souscrire") return handleSouscrire(req, res);
    if (m === "GET" && p === "/api/formules") return sendJson(res, 200, { formules: FORMULES, metiers: METIERS, wa: WA_NUMBER, methodes: METHODES });
    if (m === "POST" && p === "/api/demande") return handleDemandePublique(req, res);

    // ---- Abonné ----
    if (m === "GET" && p === "/api/abonne/moi") return handleAbonneMoi(req, res);
    if (m === "POST" && p === "/api/abonne/intervention") return handleAbonneDemande(req, res);

    // ---- Pilote (staff) ----
    if (m === "GET" && p === "/api/dashboard") return gate(req, res, isStaff, async () => sendJson(res, 200, await computeDashboard()));
    if (m === "GET" && p === "/api/indicateurs") return gate(req, res, isStaff, async () => sendJson(res, 200, await computeIndicateurs()));

    if (m === "GET" && p === "/api/abonnes") return gate(req, res, isDispatch, async () => sendJson(res, 200, { abonnes: await storeAll("abonnes") }));
    if (m === "POST" && p === "/api/abonnes") return gate(req, res, isStaff, () => handleAbonneSave(req, res));
    if (m === "POST" && p === "/api/abonnes/delete") return gate(req, res, isAdmin, () => handleDel(req, res, "abonnes"));

    if (m === "GET" && p === "/api/interventions") return gate(req, res, u => isDispatch(u) || isTech(u), () => handleInterList(req, res));
    if (m === "POST" && p === "/api/interventions") return gate(req, res, u => isDispatch(u) || isTech(u), () => handleInterSave(req, res));
    if (m === "POST" && p === "/api/interventions/delete") return gate(req, res, isAdmin, () => handleDel(req, res, "interventions"));

    if (m === "GET" && p === "/api/techniciens") return gate(req, res, isDispatch, async () => sendJson(res, 200, { techniciens: await storeAll("techniciens") }));
    if (m === "POST" && p === "/api/techniciens") return gate(req, res, isDispatch, () => handleTechSave(req, res));

    // ---- Régulation : demandes clients -> techniciens du métier ----
    if (m === "GET" && p === "/api/dispatch") return gate(req, res, isDispatch, async () => sendJson(res, 200, await computeDispatch()));
    if (m === "POST" && p === "/api/dispatch/contact") return gate(req, res, isDispatch, (u) => handleDispatchContact(req, res, u));
    if (m === "POST" && p === "/api/dispatch/assigner") return gate(req, res, isDispatch, (u) => handleDispatchAssign(req, res, u));

    // ---- Comptes du personnel (admin) ----
    if (m === "GET" && p === "/api/users") return gate(req, res, isAdmin, async () => sendJson(res, 200, { users: (await storeAll("users")).map(publicUser) }));
    if (m === "POST" && p === "/api/users") return gate(req, res, isAdmin, () => handleUserSave(req, res));
    if (m === "POST" && p === "/api/users/delete") return gate(req, res, isAdmin, async () => { const b = await jsonBody(req); const t = await storeGet("users", b.id); if (t && !isAdmin(t)) await storeDel("users", b.id); sendJson(res, 200, { ok: true }); });

    if (m === "GET" && p === "/api/stock") return gate(req, res, u => isStaff(u) || isTech(u), async () => sendJson(res, 200, { stock: (await storeAll("stock")).sort((a, b) => a.ref < b.ref ? -1 : 1) }));
    if (m === "POST" && p === "/api/stock/mouvement") return gate(req, res, u => isStaff(u) || isTech(u), () => handleMouvement(req, res));
    if (m === "GET" && p === "/api/stock/mouvements") return gate(req, res, isStaff, async () => sendJson(res, 200, { mouvements: (await storeAll("mouvements")).sort((a, b) => b.date - a.date).slice(0, 200) }));

    if (m === "GET" && p === "/api/encaissements") return gate(req, res, isStaff, async () => sendJson(res, 200, { encaissements: (await storeAll("encaissements")).sort((a, b) => b.date - a.date) }));
    if (m === "POST" && p === "/api/encaissements") return gate(req, res, isStaff, () => handleEncaisSave(req, res));

    // ---- Statique ----
    if (m === "GET" && (p === "/" || p === "/index.html")) return serveStatic(req, res, "index.html");
    if (m === "GET") return serveStatic(req, res, p);

    res.writeHead(404); res.end("not found");
  } catch (e) {
    console.error("ERR", e && e.message);
    try { sendJson(res, 500, { error: "Erreur serveur" }); } catch (_) {}
  }
});

async function gate(req, res, fn, next) { const u = await currentUser(req); if (!fn(u)) return sendJson(res, 403, { error: "Accès refusé." }); return next(u); }

// ---- Handlers Auth ----
async function handleRegister(req, res) {
  const b = await jsonBody(req);
  const email = normEmail(b.email), name = String(b.name || "").trim(), pw = String(b.password || "");
  if (!rateOk(req, 10, 10 * 60 * 1000, "register")) return sendJson(res, 429, { error: "Trop de tentatives. Réessayez dans quelques minutes." });
  if (!email || !pw || pw.length < MIN_PASS) return sendJson(res, 400, { error: `Email et mot de passe (${MIN_PASS} caractères minimum) requis.` });
  if (await userByEmail(email)) return sendJson(res, 409, { error: "Un compte existe déjà avec cet email." });
  // auto-inscription = abonné uniquement ; les comptes du personnel sont créés par l'admin (onglet Équipe)
  let role = "abonne";
  if (ADMIN_EMAILS.includes(email) || GESTION_EMAILS.includes(email)) {
    // un email du personnel ne s'inscrit seul qu'avec le code d'installation,
    // ou, pour le tout premier administrateur, tant qu'aucun admin n'existe encore
    const codeOk = ADMIN_SETUP_CODE && String(b.setupCode || "") === ADMIN_SETUP_CODE;
    const firstAdmin = !ADMIN_SETUP_CODE && ADMIN_EMAILS.includes(email) && !(await storeAll("users")).some(x => isAdmin(x));
    if (!codeOk && !firstAdmin) return sendJson(res, 403, { error: "Ce compte du personnel doit être créé par l'administrateur." });
    role = ADMIN_EMAILS.includes(email) ? "admin" : "gestionnaire";
  }
  const user = await storeSet("users", { id: crypto.randomUUID(), email, name: name || email, pass: hashPass(pw), role, phone: b.phone || null, createdAt: Date.now() });
  const token = crypto.randomBytes(24).toString("hex");
  await storeSet("sessions", { id: token, userId: user.id, at: Date.now() });
  setSession(res, token, req);
  sendJson(res, 200, { user: publicUser(user) });
}
async function handleLogin(req, res) {
  if (!rateOk(req, 20, 10 * 60 * 1000, "login")) return sendJson(res, 429, { error: "Trop de tentatives. Réessayez dans quelques minutes." });
  const b = await jsonBody(req);
  const user = await userByEmail(b.email);
  if (!user || !checkPass(b.password, user.pass)) return sendJson(res, 401, { error: "Email ou mot de passe incorrect." });
  const token = crypto.randomBytes(24).toString("hex");
  await storeSet("sessions", { id: token, userId: user.id, at: Date.now() });
  setSession(res, token, req);
  sendJson(res, 200, { user: publicUser(user) });
}
async function handleLogout(req, res) {
  const tok = parseCookies(req)[SESSION_COOKIE]; if (tok) await storeDel("sessions", tok);
  res.setHeader("Set-Cookie", `${SESSION_COOKIE}=; Path=/; Max-Age=0`);
  sendJson(res, 200, { ok: true });
}

// ---- Souscription (public) : crée un abonné + compte abonné optionnel ----
async function handleSouscrire(req, res) {
  const b = await jsonBody(req);
  const nom = String(b.nom || "").trim(), tel = String(b.tel || "").trim();
  const formule = FORMULES[b.formule] ? b.formule : null;
  if (!nom || !tel) return sendJson(res, 400, { error: "Nom et téléphone requis." });
  const ab = await storeSet("abonnes", {
    id: crypto.randomUUID(), nom, tel, quartier: b.quartier || "", formule: formule || "Confort",
    prix: FORMULES[formule || "Confort"].prix, statut: "demande",
    equipements: b.equipements || "", message: b.message || "", dateDebut: null, createdAt: Date.now()
  });
  // si un compte abonné connecté, le relier
  const u = await currentUser(req);
  if (u && u.role === "abonne") { u.abonneId = ab.id; await storeSet("users", u); }
  const texte = `Bonjour ESBAT ASSISTANCE, je souhaite souscrire la formule ${ab.formule}. Nom : ${nom}. Tél : ${tel}. Quartier : ${b.quartier || "-"}.`;
  sendJson(res, 200, { ok: true, abonneId: ab.id, wa: "https://wa.me/" + WA_NUMBER + "?text=" + encodeURIComponent(texte) });
}


// ---- anti-abus léger (mémoire) ----
function rateOk(req, max, windowMs, bucket = "") {
  const ip = bucket + ":" + String((req.headers["x-forwarded-for"] || req.socket.remoteAddress || "")).split(",")[0].trim();
  const now = Date.now(); const arr = (_rl.get(ip) || []).filter(t => now - t < windowMs);
  if (arr.length >= max) { _rl.set(ip, arr); return false; }
  arr.push(now); _rl.set(ip, arr); return true;
}
function digits(s) { return String(s || "").replace(/\D/g, ""); }
function samePhone(a, b) { const x = digits(a), y = digits(b); return x.length >= 8 && y.length >= 8 && x.slice(-8) === y.slice(-8); }

// ---- Demande publique : le client clique sur le métier de son problème ----
async function handleDemandePublique(req, res) {
  if (!rateOk(req, 8, 10 * 60 * 1000)) return sendJson(res, 429, { error: "Trop de demandes. Réessayez dans quelques minutes." });
  const b = await jsonBody(req);
  const nom = String(b.nom || "").trim().slice(0, 80), tel = String(b.tel || "").trim().slice(0, 30);
  if (!nom || digits(tel).length < 8) return sendJson(res, 400, { error: "Nom et numéro de téléphone valides requis." });
  const metier = METIERS.includes(b.metier) ? b.metier : null;
  if (!metier) return sendJson(res, 400, { error: "Choisissez le métier concerné." });
  const abonnes = await storeAll("abonnes");
  const ab = abonnes.find(a => samePhone(a.tel, tel)) || null;
  const it = await storeSet("interventions", {
    id: crypto.randomUUID(), abonneId: ab ? ab.id : null, type: "curative", metier,
    description: String(b.description || "").slice(0, 600), priorite: b.priorite === "urgence" ? "urgence" : "courante",
    statut: "demande", technicienId: null, secteur: null, source: "site", contacts: [],
    contactNom: nom, contactTel: tel, contactQuartier: String(b.quartier || "").slice(0, 80),
    dateDemande: Date.now(), datePlanifiee: null, dateDebut: null, dateFin: null, pieces: [], createdAt: Date.now()
  });
  const texte = `Bonjour ESBAT, j'ai un problème de ${metier}${b.priorite === "urgence" ? " (URGENT)" : ""}. ${String(b.description || "").slice(0, 200)} — ${nom}, ${tel}, ${b.quartier || ""}`;
  sendJson(res, 200, { ok: true, id: it.id, abonne: !!ab, wa: "https://wa.me/" + WA_NUMBER + "?text=" + encodeURIComponent(texte) });
}

// ---- Régulation ----
function clientDe(i, abonnes) {
  const a = i.abonneId ? abonnes.find(x => x.id === i.abonneId) : null;
  return {
    nom: a ? a.nom : (i.contactNom || "Client"), tel: a ? a.tel : (i.contactTel || ""),
    quartier: a ? (a.quartier || i.contactQuartier || "") : (i.contactQuartier || ""),
    formule: a ? a.formule : null, abonne: !!a
  };
}
function secteurMatch(t, quartier) {
  const q = String(quartier || "").toLowerCase(), s = String(t.secteur || "").toLowerCase();
  if (!q || !s) return false;
  return s.split(/[\/,;|-]+/).map(x => x.trim()).filter(x => x.length > 2).some(x => q.includes(x) || x.includes(q));
}
async function computeDispatch() {
  const [inters, abonnes, techs] = await Promise.all([storeAll("interventions"), storeAll("abonnes"), storeAll("techniciens")]);
  const ouvertes = inters.filter(i => ["demande", "planifie", "en_cours"].includes(i.statut));
  const charge = {}; ouvertes.forEach(i => { if (i.technicienId) charge[i.technicienId] = (charge[i.technicienId] || 0) + 1; });
  const tOut = techs.map(t => ({ id: t.id, nom: t.nom, tel: t.tel || "", metiers: t.metiers || [], secteur: t.secteur || "", actif: t.actif !== false, charge: charge[t.id] || 0 }));
  const demandes = ouvertes.map(i => {
    const c = clientDe(i, abonnes);
    const sugg = tOut.filter(t => t.actif && t.metiers.includes(i.metier))
      .map(t => Object.assign({}, t, { secteurOk: secteurMatch(t, c.quartier) }))
      .sort((a, b) => (b.secteurOk - a.secteurOk) || (a.charge - b.charge) || (a.nom < b.nom ? -1 : 1));
    return {
      id: i.id, metier: i.metier, description: i.description || "", priorite: i.priorite || "courante", statut: i.statut,
      type: i.type, source: i.source || "abonne", dateDemande: i.dateDemande || i.createdAt, technicienId: i.technicienId || null,
      contacts: i.contacts || [], client: c, suggestions: sugg
    };
  }).sort((a, b) => ((b.priorite === "urgence") - (a.priorite === "urgence")) || (a.dateDemande - b.dateDemande));
  const parMetier = {}; METIERS.forEach(m => { parMetier[m] = tOut.filter(t => t.actif && t.metiers.includes(m)); });
  return { demandes, techniciens: tOut, parMetier, nouvelles: demandes.filter(d => d.statut === "demande" && !d.technicienId).length, ts: Date.now() };
}
async function handleDispatchContact(req, res, u) {
  const b = await jsonBody(req);
  const it = await storeGet("interventions", b.interventionId); const t = await storeGet("techniciens", b.technicienId);
  if (!it || !t) return sendJson(res, 404, { error: "Introuvable." });
  it.contacts = (it.contacts || []).concat([{ technicienId: t.id, technicienNom: t.nom, canal: b.canal === "whatsapp" ? "whatsapp" : "appel", par: u.name || u.email, at: Date.now() }]).slice(-20);
  await storeSet("interventions", it);
  sendJson(res, 200, { ok: true });
}
async function handleDispatchAssign(req, res, u) {
  const b = await jsonBody(req);
  const it = await storeGet("interventions", b.interventionId);
  if (!it) return sendJson(res, 404, { error: "Intervention introuvable." });
  if (!b.technicienId) { it.technicienId = null; if (it.statut === "planifie") it.statut = "demande"; }
  else {
    const t = await storeGet("techniciens", b.technicienId);
    if (!t) return sendJson(res, 404, { error: "Technicien introuvable." });
    it.technicienId = t.id; it.secteur = t.secteur || it.secteur || null;
    if (it.statut === "demande") it.statut = "planifie";
    it.assignePar = u.name || u.email; it.assigneAt = Date.now();
  }
  await storeSet("interventions", it);
  sendJson(res, 200, { ok: true, intervention: it });
}

// ---- Comptes du personnel ----
async function handleUserSave(req, res) {
  const b = await jsonBody(req);
  const role = ["gestionnaire", "regulateur", "technicien", "abonne"].includes(b.role) ? b.role : null;
  let user = b.id ? await storeGet("users", b.id) : null;
  if (!user) {
    const email = normEmail(b.email), pw = String(b.password || "");
    if (!email || pw.length < MIN_PASS) return sendJson(res, 400, { error: `Email et mot de passe (${MIN_PASS} caractères minimum) requis.` });
    if (!role) return sendJson(res, 400, { error: "Rôle invalide." });
    if (await userByEmail(email)) return sendJson(res, 409, { error: "Un compte existe déjà avec cet email." });
    user = { id: crypto.randomUUID(), email, createdAt: Date.now() };
    user.pass = hashPass(pw);
  } else if (b.password) {
    if (String(b.password).length < MIN_PASS) return sendJson(res, 400, { error: `Mot de passe trop court (${MIN_PASS} caractères minimum).` });
    user.pass = hashPass(b.password);
  }
  if (isAdmin(user) && b.id) return sendJson(res, 400, { error: "Compte administrateur non modifiable ici." });
  if (b.name != null) user.name = String(b.name).trim() || user.email;
  if (b.phone != null) user.phone = String(b.phone).trim() || null;
  if (role) user.role = role;
  if (user.role === "technicien") {
    let tid = b.technicienId || user.technicienId || null;
    if (!tid) {
      const t = await storeSet("techniciens", { id: crypto.randomUUID(), nom: user.name || user.email, tel: user.phone || "", metiers: [], secteur: "", actif: true, createdAt: Date.now() });
      tid = t.id;
    }
    user.technicienId = tid;
  }
  await storeSet("users", user);
  sendJson(res, 200, { ok: true, user: publicUser(user) });
}

// ---- Abonné ----
async function handleAbonneMoi(req, res) {
  const u = await currentUser(req); if (!u || u.role !== "abonne") return sendJson(res, 403, { error: "Réservé aux abonnés." });
  const ab = u.abonneId ? await storeGet("abonnes", u.abonneId) : null;
  const techs = await storeAll("techniciens");
  const inters = ab ? (await storeAll("interventions")).filter(i => i.abonneId === ab.id).sort((a, b) => b.createdAt - a.createdAt)
    .map(i => { const t = techs.find(x => x.id === i.technicienId); return Object.assign({}, i, { technicienNom: t ? t.nom : null, contacts: undefined }); }) : [];
  sendJson(res, 200, { abonne: ab, interventions: inters });
}
async function handleAbonneDemande(req, res) {
  const u = await currentUser(req); if (!u || u.role !== "abonne" || !u.abonneId) return sendJson(res, 403, { error: "Aucun contrat rattaché." });
  const b = await jsonBody(req);
  const it = await storeSet("interventions", {
    id: crypto.randomUUID(), abonneId: u.abonneId, type: "curative",
    metier: METIERS.includes(b.metier) ? b.metier : "Climatisation",
    description: String(b.description || "").slice(0, 600), priorite: b.priorite === "urgence" ? "urgence" : "courante",
    statut: "demande", technicienId: null, secteur: null,
    dateDemande: Date.now(), datePlanifiee: null, dateDebut: null, dateFin: null, pieces: [], createdAt: Date.now()
  });
  sendJson(res, 200, { ok: true, intervention: it });
}

// ---- Abonnés (staff) ----
async function handleAbonneSave(req, res) {
  const b = await jsonBody(req);
  let ab = b.id ? await storeGet("abonnes", b.id) : null;
  ab = ab || { id: crypto.randomUUID(), createdAt: Date.now() };
  ["nom", "tel", "quartier", "equipements"].forEach(k => { if (b[k] != null) ab[k] = b[k]; });
  if (b.formule && FORMULES[b.formule]) { ab.formule = b.formule; ab.prix = FORMULES[b.formule].prix; }
  if (b.statut && ["demande", "actif", "suspendu", "resilie"].includes(b.statut)) {
    ab.statut = b.statut; if (b.statut === "actif" && !ab.dateDebut) ab.dateDebut = Date.now();
  }
  await storeSet("abonnes", ab);
  sendJson(res, 200, { ok: true, abonne: ab });
}

// ---- Interventions ----
async function handleInterList(req, res) {
  const u = await currentUser(req);
  let list = await storeAll("interventions");
  if (isTech(u)) list = list.filter(i => i.technicienId === u.technicienId);
  // enrichir avec nom abonné
  const abonnes = await storeAll("abonnes");
  list = list.map(i => { const c = clientDe(i, abonnes); const out = Object.assign({}, i, { abonneNom: c.nom, abonneTel: c.tel, quartier: c.quartier }); if (isTech(u)) { out.contacts = undefined; } return out; });
  list.sort((a, b) => (b.dateDemande || b.createdAt) - (a.dateDemande || a.createdAt));
  sendJson(res, 200, { interventions: list });
}
async function handleInterSave(req, res) {
  const u = await currentUser(req);
  const b = await jsonBody(req);
  let it = b.id ? await storeGet("interventions", b.id) : null;
  it = it || { id: crypto.randomUUID(), type: "curative", statut: "demande", dateDemande: Date.now(), pieces: [], createdAt: Date.now() };
  // techniciens : limités au changement de statut et à leurs interventions
  if (isTech(u)) {
    if (it.technicienId !== u.technicienId) return sendJson(res, 403, { error: "Intervention non assignée." });
    if (b.statut && ["en_cours", "termine"].includes(b.statut)) {
      it.statut = b.statut;
      if (b.statut === "en_cours" && !it.dateDebut) it.dateDebut = Date.now();
      if (b.statut === "termine") it.dateFin = Date.now();
    }
  } else {
    ["abonneId", "metier", "description", "secteur"].forEach(k => { if (b[k] != null) it[k] = b[k]; });
    if (b.type && ["preventive", "curative"].includes(b.type)) it.type = b.type;
    if (b.priorite && ["urgence", "courante"].includes(b.priorite)) it.priorite = b.priorite;
    if (b.technicienId !== undefined) it.technicienId = b.technicienId || null;
    if (b.datePlanifiee !== undefined) it.datePlanifiee = b.datePlanifiee || null;
    if (b.statut && ["demande", "planifie", "en_cours", "termine", "annule"].includes(b.statut)) {
      it.statut = b.statut;
      if (b.statut === "en_cours" && !it.dateDebut) it.dateDebut = Date.now();
      if (b.statut === "termine" && !it.dateFin) it.dateFin = Date.now();
    }
  }
  await storeSet("interventions", it);
  sendJson(res, 200, { ok: true, intervention: it });
}

// ---- Techniciens ----
async function handleTechSave(req, res) {
  const b = await jsonBody(req);
  let t = b.id ? await storeGet("techniciens", b.id) : null;
  t = t || { id: crypto.randomUUID(), createdAt: Date.now() };
  ["nom", "secteur"].forEach(k => { if (b[k] != null) t[k] = String(b[k]).slice(0, 120); });
  if (b.tel != null) t.tel = String(b.tel).trim().slice(0, 30);
  if (Array.isArray(b.metiers)) t.metiers = b.metiers.filter(m => METIERS.includes(m));
  if (b.actif != null) t.actif = !!b.actif;
  if (b.primeBase != null) t.primeBase = parseInt(b.primeBase, 10) || 0;
  await storeSet("techniciens", t);
  sendJson(res, 200, { ok: true, technicien: t });
}

// ---- Magasin ----
async function handleMouvement(req, res) {
  const u = await currentUser(req);
  const b = await jsonBody(req);
  const ref = await storeGet("stock", b.refId);
  if (!ref) return sendJson(res, 404, { error: "Référence introuvable." });
  const qte = Math.max(1, parseInt(b.qte, 10) || 0);
  const type = b.type === "entree" ? "entree" : "sortie";
  if (type === "sortie" && qte > (ref.qte || 0)) return sendJson(res, 400, { error: "Stock insuffisant (" + (ref.qte || 0) + " en stock)." });
  ref.qte = (ref.qte || 0) + (type === "entree" ? qte : -qte);
  await storeSet("stock", ref);
  await storeSet("mouvements", { id: crypto.randomUUID(), refId: ref.id, refNom: ref.nom, type, qte, motif: String(b.motif || "").slice(0, 200), interventionId: b.interventionId || null, par: u.name || u.email, date: Date.now() });
  sendJson(res, 200, { ok: true, stock: ref });
}

// ---- Encaissements ----
async function handleEncaisSave(req, res) {
  const u = await currentUser(req);
  const b = await jsonBody(req);
  const montant = parseInt(b.montant, 10) || 0;
  if (montant <= 0) return sendJson(res, 400, { error: "Montant invalide." });
  const e = await storeSet("encaissements", {
    id: crypto.randomUUID(), abonneId: b.abonneId || null, montant,
    type: ["abonnement", "piece"].includes(b.type) ? b.type : "abonnement",
    methode: METHODES.includes(b.methode) ? b.methode : "wave",
    reference: String(b.reference || "").slice(0, 60), numero: String(b.numero || "").slice(0, 30),
    periode: b.periode || moisCle(), date: Date.now(), par: u.name || u.email
  });
  sendJson(res, 200, { ok: true, encaissement: e });
}

async function handleDel(req, res, coll) { const b = await jsonBody(req); if (b.id) await storeDel(coll, b.id); sendJson(res, 200, { ok: true }); }

// ============================================================
ensureSeed().then(() => {
  server.listen(PORT, () => {
    console.log(`ESBAT Pilote — en marche sur http://localhost:${PORT}  (base: ${USE_DB ? "Supabase" : "fichier local"})`);
  });
});
process.on("uncaughtException", e => console.error("UNCAUGHT", e && e.message));
