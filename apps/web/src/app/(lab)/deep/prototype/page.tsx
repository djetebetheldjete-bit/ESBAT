"use client";

import { useState } from "react";
import LoginRequired from "@/components/LoginRequired";
import NoteAction from "@/components/NoteAction";
import { ErrorNote, Loading, PageTitle, StatusPill } from "@/components/ui";
import { api, ApiError, formatDate } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";

interface Req { id: string; ref: string; category: string; statement: string; rationale: string | null; source: string | null; verification: string; status: string; status_note: string | null; created_by: string; created_by_id: string | null; validated_by: string | null; tests: { id: string; ref: string; status: string; outcome: string | null }[] }
interface Comp { id: string; subsystem: string; name: string; reference: string | null; supplier: string | null; quantity: number; unit_cost: number | null; currency: string | null; cost_source: string | null; total: number | null; status: string; datasheet_url: string | null; notes: string | null }
interface Budget { by_currency: { currency: string; engage: number; prevu: number }[]; unpriced: number; note: string }
interface Test { id: string; ref: string; title: string; kind: string; status: string; vehicle: { id: string; name: string } | null; planned_date: string | null; location: string | null; procedure: string; requirements: { id: string; ref: string; statement: string }[]; executed_at: string | null; conducted_by: string | null; results: { requirement_id: string; outcome: string; measured: string | null; note: string | null }[]; conclusion: string | null; max_depth_tested_m: number | null; recorded_by: string | null; recorded_by_id: string | null; reviewed_by: string | null; reviewed_at: string | null; review_note: string | null }
interface Summary { milestones: { label: string; done: boolean; detail: string }[]; requirements: Record<string, number>; tests: Record<string, number>; components: Record<string, number>; budget: Budget }

const CAT: Record<string, string> = { securite: "Sécurité", structure: "Structure", profondeur: "Profondeur", navigation: "Navigation", communications: "Communications", energie: "Énergie", propulsion: "Propulsion", imagerie: "Imagerie", prelevement: "Prélèvement", logiciel: "Logiciel", reglementation: "Réglementation" };
const VERIF: Record<string, string> = { analyse: "Analyse", essai: "Essai", inspection: "Inspection", demonstration: "Démonstration" };
const RSTAT: Record<string, { label: string; tone: "ok" | "wait" | "fail" | "muted" }> = { proposee: { label: "Proposée", tone: "muted" }, validee: { label: "Validée", tone: "wait" }, verifiee: { label: "Vérifiée", tone: "ok" }, non_conforme: { label: "Non conforme", tone: "fail" }, abandonnee: { label: "Abandonnée", tone: "muted" } };
const CSTAT: Record<string, string> = { a_choisir: "À choisir", devis: "Devis", commande: "Commandé", recu: "Reçu", installe: "Installé", rejete: "Écarté" };
const KIND: Record<string, string> = { banc: "Banc", etancheite: "Étanchéité", pression: "Caisson pressurisé", bassin: "Bassin", mer: "Mer" };
const TSTAT: Record<string, { label: string; tone: "ok" | "wait" | "muted" }> = { planifie: { label: "Planifié", tone: "muted" }, realise: { label: "Réalisé, à relire", tone: "wait" }, relu: { label: "Relu", tone: "ok" } };
const OUT: Record<string, string> = { conforme: "Conforme", non_conforme: "Non conforme", non_teste: "Non testé" };
const money = (n: number, cur: string) => n.toLocaleString("fr-FR", { style: "currency", currency: cur, maximumFractionDigits: cur === "XOF" ? 0 : 2 });
const num = (v: FormDataEntryValue | null) => (v === null || String(v).trim() === "" ? null : Number(String(v).replace(",", ".")));

function Problem({ err }: { err: ApiError | null }) {
  if (!err) return null;
  return <div role="alert" className="mt-3 rounded-md border border-alert/50 bg-alert/5 px-4 py-3 text-sm text-alert">{err.message}{err.problems.length > 0 && <ul className="mt-1 list-disc pl-5">{err.problems.map((p) => <li key={p}>{p}</li>)}</ul>}</div>;
}

function Requirements({ onChange }: { onChange: () => void }) {
  const { user } = useAuth();
  const list = useApi<Req[]>("/prototype/requirements");
  const [err, setErr] = useState<ApiError | null>(null);
  const reviewer = user && ["admin", "chercheur"].includes(user.role);
  const reload = () => { list.reload(); onChange(); };
  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget; const f = new FormData(form);
    setErr(null);
    try { await api("/prototype/requirements", { method: "POST", body: JSON.stringify({ category: f.get("category"), verification: f.get("verification"), statement: f.get("statement"), rationale: f.get("rationale") || null, source: f.get("source") || null }) }); form.reset(); reload(); }
    catch (e2) { setErr(e2 as ApiError); }
  }
  const decide = async (r: Req, decision: string, note: string) => {
    try { await api(`/prototype/requirements/${r.id}/decision`, { method: "POST", body: JSON.stringify({ decision, note }) }); reload(); return true; }
    catch (e2) { setErr(e2 as ApiError); return false; }
  };
  return (
    <section>
      <p className="max-w-3xl text-sm text-kelp">Ce que le véhicule doit faire, de façon mesurable. Une exigence est validée par une autre personne que son auteur, puis vérifiée par un essai relu.</p>
      {list.data?.length === 0 && <p className="mt-4 text-sm text-kelp">Aucune exigence rédigée.</p>}
      <ul className="mt-4 text-sm">{list.data?.map((r) => (
        <li key={r.id} className="border-t border-shelf/70 py-3">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <span className="max-w-3xl"><span className="text-kelp">{r.ref} · {CAT[r.category]}</span> {r.statement}</span>
            <StatusPill tone={RSTAT[r.status].tone}>{RSTAT[r.status].label}</StatusPill>
          </div>
          <p className="text-xs text-kelp">Vérification : {VERIF[r.verification]}{r.source ? ` · source : ${r.source}` : ""} · rédigée par {r.created_by}{r.validated_by ? `, validée par ${r.validated_by}` : ""}{r.tests.length ? ` · essais : ${r.tests.map((t) => `${t.ref}${t.outcome ? ` (${OUT[t.outcome].toLowerCase()})` : ""}`).join(", ")}` : ""}</p>
          {r.rationale && <p className="text-xs">{r.rationale}</p>}
          {r.status_note && <p className="text-xs text-kelp">{r.status_note}</p>}
          {reviewer && <div className="mt-2 flex flex-wrap gap-2">
            {r.status === "proposee" && r.created_by_id !== user?.id && <NoteAction label="Valider" prompt="Pourquoi cette exigence est juste et mesurable" onConfirm={(n) => decide(r, "valider", n)} />}
            {r.status !== "abandonnee" && <NoteAction label="Abandonner" prompt="Motif de l’abandon" onConfirm={(n) => decide(r, "abandonner", n)} />}
          </div>}
        </li>))}</ul>
      <details className="mt-6 text-sm"><summary className="cursor-pointer text-lagoon">Rédiger une exigence</summary>
        <form onSubmit={create} className="mt-3 grid max-w-4xl gap-3 sm:grid-cols-3">
          <label><span className="mb-1 block text-kelp">Catégorie</span><select name="category" className="field">{Object.entries(CAT).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label><span className="mb-1 block text-kelp">Vérifiée par</span><select name="verification" className="field" defaultValue="essai">{Object.entries(VERIF).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label><span className="mb-1 block text-kelp">Source</span><input name="source" className="field" placeholder="cahier des charges, norme…" /></label>
          <label className="sm:col-span-3"><span className="mb-1 block text-kelp">Exigence (« Le véhicule doit… », avec une valeur mesurable)</span><textarea name="statement" required minLength={10} rows={2} className="field" /></label>
          <label className="sm:col-span-3"><span className="mb-1 block text-kelp">Justification (facultatif)</span><input name="rationale" className="field" /></label>
          <div className="sm:col-span-3"><button className="btn btn-primary">Proposer</button></div>
        </form></details>
      <Problem err={err} />
    </section>
  );
}

function Components({ onChange }: { onChange: () => void }) {
  const list = useApi<{ items: Comp[]; budget: Budget }>("/prototype/components");
  const [err, setErr] = useState<ApiError | null>(null);
  const [edit, setEdit] = useState<Comp | "new" | null>(null);
  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body = { subsystem: f.get("subsystem"), name: f.get("name"), reference: f.get("reference") || null, supplier: f.get("supplier") || null, quantity: num(f.get("quantity")) ?? 1, unit_cost: num(f.get("unit_cost")), currency: (f.get("currency") as string)?.toUpperCase() || null, cost_source: f.get("cost_source") || null, status: f.get("status"), datasheet_url: f.get("datasheet_url") || null, notes: f.get("notes") || null };
    setErr(null);
    try { await api(edit === "new" ? "/prototype/components" : `/prototype/components/${(edit as Comp).id}`, { method: edit === "new" ? "POST" : "PUT", body: JSON.stringify(body) }); setEdit(null); list.reload(); onChange(); }
    catch (e2) { setErr(e2 as ApiError); }
  }
  const c = edit && edit !== "new" ? edit : null;
  return (
    <section>
      <p className="max-w-3xl text-sm text-kelp">Pièces du prototype et leur coût tel que devisé ou facturé. Les totaux restent par devise : aucun taux de change n’est supposé.</p>
      {list.data && (
        <div className="mt-4 flex flex-wrap gap-6 text-sm">
          {list.data.budget.by_currency.length === 0 ? <span className="text-kelp">Aucun coût saisi.</span> : list.data.budget.by_currency.map((b) => (
            <span key={b.currency}><span className="font-display text-lg">{money(b.engage, b.currency)}</span> <span className="text-kelp">engagés</span> · {money(b.prevu, b.currency)} <span className="text-kelp">prévus</span></span>))}
          {list.data.budget.unpriced > 0 && <span className="text-n-prevision">{list.data.budget.unpriced} pièce(s) sans coût</span>}
        </div>
      )}
      {list.data?.items.length === 0 && <p className="mt-4 text-sm text-kelp">Nomenclature vide.</p>}
      {list.data && list.data.items.length > 0 && (
        <div className="mt-4 overflow-x-auto"><table className="w-full text-sm">
          <thead className="text-kelp"><tr>{["Sous-système", "Pièce", "Fournisseur", "Qté", "Coût unitaire", "Total", "Statut", ""].map((h) => <th key={h} className="py-1 pr-3 text-left font-normal">{h}</th>)}</tr></thead>
          <tbody>{list.data.items.map((x) => (
            <tr key={x.id} className="border-t border-shelf/60 align-top">
              <td className="py-1.5 pr-3">{x.subsystem}</td>
              <td className="pr-3">{x.datasheet_url ? <a href={x.datasheet_url} target="_blank" rel="noreferrer" className="text-lagoon underline underline-offset-2">{x.name}</a> : x.name}{x.reference && <span className="block text-xs text-kelp">{x.reference}</span>}</td>
              <td className="pr-3">{x.supplier ?? "—"}</td><td className="pr-3">{x.quantity}</td>
              <td className="pr-3">{x.unit_cost != null ? money(x.unit_cost, x.currency!) : "—"}{x.cost_source && <span className="block text-xs text-kelp">{x.cost_source}</span>}</td>
              <td className="pr-3">{x.total != null ? money(x.total, x.currency!) : "—"}</td>
              <td className="pr-3">{CSTAT[x.status]}</td>
              <td><button className="text-lagoon underline underline-offset-2" onClick={() => setEdit(x)}>Modifier</button></td>
            </tr>))}</tbody>
        </table></div>
      )}
      {!edit && <button className="btn btn-quiet mt-4" onClick={() => setEdit("new")}>Ajouter une pièce</button>}
      {edit && (
        <form key={c?.id ?? "new"} onSubmit={save} className="mt-4 grid max-w-4xl gap-3 rounded-md border border-shelf p-4 text-sm sm:grid-cols-3">
          <label><span className="mb-1 block text-kelp">Sous-système</span><input name="subsystem" required minLength={2} className="field" defaultValue={c?.subsystem} /></label>
          <label><span className="mb-1 block text-kelp">Pièce</span><input name="name" required minLength={2} className="field" defaultValue={c?.name} /></label>
          <label><span className="mb-1 block text-kelp">Référence fabricant</span><input name="reference" className="field" defaultValue={c?.reference ?? ""} /></label>
          <label><span className="mb-1 block text-kelp">Fournisseur</span><input name="supplier" className="field" defaultValue={c?.supplier ?? ""} /></label>
          <label><span className="mb-1 block text-kelp">Quantité</span><input name="quantity" inputMode="numeric" className="field" defaultValue={c?.quantity ?? 1} /></label>
          <label><span className="mb-1 block text-kelp">Statut</span><select name="status" className="field" defaultValue={c?.status ?? "a_choisir"}>{Object.entries(CSTAT).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label><span className="mb-1 block text-kelp">Coût unitaire</span><input name="unit_cost" inputMode="decimal" className="field" defaultValue={c?.unit_cost ?? ""} /></label>
          <label><span className="mb-1 block text-kelp">Devise (XOF, EUR, USD…)</span><input name="currency" maxLength={3} className="field uppercase" defaultValue={c?.currency ?? ""} /></label>
          <label><span className="mb-1 block text-kelp">Source du coût (devis, facture)</span><input name="cost_source" className="field" defaultValue={c?.cost_source ?? ""} /></label>
          <label className="sm:col-span-3"><span className="mb-1 block text-kelp">Fiche technique (adresse)</span><input name="datasheet_url" className="field" defaultValue={c?.datasheet_url ?? ""} /></label>
          <label className="sm:col-span-3"><span className="mb-1 block text-kelp">Notes</span><input name="notes" className="field" defaultValue={c?.notes ?? ""} /></label>
          <div className="flex gap-2 sm:col-span-3"><button className="btn btn-primary">Enregistrer</button><button type="button" className="btn btn-quiet" onClick={() => setEdit(null)}>Annuler</button></div>
        </form>
      )}
      <Problem err={err} />
    </section>
  );
}

function Tests({ onChange }: { onChange: () => void }) {
  const { user } = useAuth();
  const list = useApi<Test[]>("/prototype/tests");
  const reqs = useApi<Req[]>("/prototype/requirements");
  const vehicles = useApi<{ id: string; name: string }[]>("/deep/vehicles");
  const [err, setErr] = useState<ApiError | null>(null);
  const [recording, setRecording] = useState<string | null>(null);
  const reviewer = user && ["admin", "chercheur"].includes(user.role);
  const reload = () => { list.reload(); reqs.reload(); onChange(); };
  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget; const f = new FormData(form);
    setErr(null);
    try { await api("/prototype/tests", { method: "POST", body: JSON.stringify({ title: f.get("title"), kind: f.get("kind"), vehicle_id: f.get("vehicle_id") || null, planned_date: f.get("planned_date") || null, location: f.get("location") || null, procedure: f.get("procedure"), requirement_ids: f.getAll("reqs") }) }); form.reset(); reload(); }
    catch (e2) { setErr(e2 as ApiError); }
  }
  async function record(t: Test, e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const at = f.get("executed_at");
    setErr(null);
    try {
      await api(`/prototype/tests/${t.id}/results`, { method: "POST", body: JSON.stringify({ executed_at: at ? new Date(String(at)).toISOString() : null, conducted_by: f.get("conducted_by"), conclusion: f.get("conclusion"), max_depth_tested_m: num(f.get("max_depth")),
        results: t.requirements.map((r) => ({ requirement_id: r.id, outcome: f.get(`o_${r.id}`), measured: f.get(`m_${r.id}`) || null, note: f.get(`n_${r.id}`) || null })) }) });
      setRecording(null); reload();
    } catch (e2) { setErr(e2 as ApiError); }
  }
  const review = async (t: Test, note: string) => {
    try { await api(`/prototype/tests/${t.id}/review`, { method: "POST", body: JSON.stringify({ decision: "accepter", note }) }); reload(); return true; } catch (e2) { setErr(e2 as ApiError); return false; }
  };
  const certify = async (t: Test, note: string) => {
    const d = Number(prompt(`Profondeur d’emploi (m), au plus ${t.max_depth_tested_m} m :`)?.replace(",", "."));
    if (!d) return false;
    try { await api(`/prototype/tests/${t.id}/certify-depth`, { method: "POST", body: JSON.stringify({ operating_depth_m: d, note }) }); reload(); return true; } catch (e2) { setErr(e2 as ApiError); return false; }
  };
  const usable = (reqs.data ?? []).filter((r) => r.status !== "abandonnee");
  return (
    <section>
      <p className="max-w-3xl text-sm text-kelp">Banc, étanchéité, caisson pressurisé, bassin, puis mer. Les résultats sont saisis après l’essai et relus par une autre personne ; la relecture met à jour les exigences. Seul un essai en caisson relu et conforme permet de fixer la profondeur d’emploi du véhicule.</p>
      {list.data?.length === 0 && <p className="mt-4 text-sm text-kelp">Aucun essai planifié.</p>}
      <ul className="mt-4 text-sm">{list.data?.map((t) => (
        <li key={t.id} className="border-t border-shelf/70 py-3">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <span><span className="text-kelp">{t.ref} · {KIND[t.kind]}</span> {t.title}</span>
            <StatusPill tone={TSTAT[t.status].tone}>{TSTAT[t.status].label}</StatusPill>
          </div>
          <p className="text-xs text-kelp">{t.vehicle ? `${t.vehicle.name} · ` : ""}{t.planned_date ? `prévu le ${formatDate(t.planned_date, false)}` : "date à fixer"}{t.location ? ` · ${t.location}` : ""} · exigences : {t.requirements.map((r) => r.ref).join(", ")}</p>
          <details className="mt-1 text-xs"><summary className="cursor-pointer text-kelp">Procédure{t.executed_at ? " et résultats" : ""}</summary>
            <p className="mt-1 whitespace-pre-wrap">{t.procedure}</p>
            {t.executed_at && <>
              <p className="mt-2">Réalisé le {formatDate(t.executed_at)} par {t.conducted_by}{t.max_depth_tested_m ? `, profondeur équivalente ${t.max_depth_tested_m} m` : ""} · saisi par {t.recorded_by}</p>
              <ul className="mt-1">{t.results.map((x) => { const r = t.requirements.find((q) => q.id === x.requirement_id); return <li key={x.requirement_id}>{r?.ref} : <span className={x.outcome === "conforme" ? "text-lagoon" : x.outcome === "non_conforme" ? "text-alert" : "text-kelp"}>{OUT[x.outcome]}</span>{x.measured ? ` · ${x.measured}` : ""}{x.note ? ` · ${x.note}` : ""}</li>; })}</ul>
              <p className="mt-1">Conclusion : {t.conclusion}</p>
              {t.reviewed_by && <p className="mt-1 text-kelp">Relu par {t.reviewed_by}, {formatDate(t.reviewed_at)} : {t.review_note}</p>}
            </>}
          </details>
          <div className="mt-2 flex flex-wrap gap-2">
            {t.status === "planifie" && recording !== t.id && <button className="btn btn-quiet py-1.5" onClick={() => setRecording(t.id)}>Saisir les résultats</button>}
            {t.status === "realise" && reviewer && t.recorded_by_id !== user?.id && <NoteAction label="Relire et accepter" prompt="Ce qui a été vérifié (mesures, photos, enregistrements)" onConfirm={(n) => review(t, n)} />}
            {t.status === "relu" && t.kind === "pression" && user?.role === "admin" && t.vehicle && t.results.every((x) => x.outcome === "conforme") && <NoteAction label="Fixer la profondeur d’emploi" prompt="Marge de sécurité retenue et justification" onConfirm={(n) => certify(t, n)} />}
          </div>
          {recording === t.id && (
            <form onSubmit={(e) => record(t, e)} className="mt-3 space-y-3 rounded-md border border-shelf p-3">
              <div className="grid gap-3 sm:grid-cols-3">
                <label><span className="mb-1 block text-xs text-kelp">Date et heure de l’essai</span><input name="executed_at" type="datetime-local" required className="field" /></label>
                <label><span className="mb-1 block text-xs text-kelp">Réalisé par</span><input name="conducted_by" required minLength={2} className="field" /></label>
                {t.kind === "pression" && <label><span className="mb-1 block text-xs text-kelp">Profondeur équivalente atteinte (m)</span><input name="max_depth" required inputMode="decimal" className="field" /></label>}
              </div>
              {t.requirements.map((r) => (
                <div key={r.id} className="grid gap-2 sm:grid-cols-[1fr_10rem_12rem_12rem]">
                  <span className="text-xs">{r.ref} · {r.statement}</span>
                  <select name={`o_${r.id}`} className="field">{Object.entries(OUT).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
                  <input name={`m_${r.id}`} className="field" placeholder="Valeur mesurée" aria-label="Valeur mesurée" />
                  <input name={`n_${r.id}`} className="field" placeholder="Note" aria-label="Note" />
                </div>))}
              <label className="block"><span className="mb-1 block text-xs text-kelp">Conclusion</span><textarea name="conclusion" required minLength={10} rows={2} className="field" /></label>
              <div className="flex gap-2"><button className="btn btn-primary">Enregistrer les résultats</button><button type="button" className="btn btn-quiet" onClick={() => setRecording(null)}>Annuler</button></div>
            </form>
          )}
        </li>))}</ul>
      <details className="mt-6 text-sm"><summary className="cursor-pointer text-lagoon">Planifier un essai</summary>
        {usable.length === 0 ? <p className="mt-2 text-kelp">Rédigez d’abord les exigences que l’essai vérifiera.</p> : (
          <form onSubmit={create} className="mt-3 grid max-w-4xl gap-3 sm:grid-cols-3">
            <label className="sm:col-span-2"><span className="mb-1 block text-kelp">Titre</span><input name="title" required minLength={3} className="field" /></label>
            <label><span className="mb-1 block text-kelp">Type</span><select name="kind" className="field">{Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
            <label><span className="mb-1 block text-kelp">Véhicule</span><select name="vehicle_id" className="field"><option value="">Aucun (pièce isolée)</option>{vehicles.data?.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
            <label><span className="mb-1 block text-kelp">Date prévue</span><input name="planned_date" type="date" className="field" /></label>
            <label><span className="mb-1 block text-kelp">Lieu</span><input name="location" className="field" /></label>
            <label className="sm:col-span-3"><span className="mb-1 block text-kelp">Procédure</span><textarea name="procedure" required minLength={20} rows={3} className="field" /></label>
            <fieldset className="sm:col-span-3"><legend className="mb-1 text-kelp">Exigences vérifiées</legend>
              <div className="max-h-48 overflow-auto rounded-md border border-shelf p-2">{usable.map((r) => <label key={r.id} className="flex items-start gap-2 py-0.5"><input type="checkbox" name="reqs" value={r.id} className="mt-1" />{r.ref} · {r.statement}</label>)}</div></fieldset>
            <div className="sm:col-span-3"><button className="btn btn-primary">Planifier</button></div>
          </form>
        )}</details>
      <Problem err={err} />
    </section>
  );
}

function Maintenance() {
  const list = useApi<{ id: string; vehicle: string; component: string | null; subsystem: string; kind: string; description: string; performed_at: string; performed_by: string; recorded_by: string }[]>("/prototype/maintenance");
  const vehicles = useApi<{ id: string; name: string }[]>("/deep/vehicles");
  const [err, setErr] = useState<ApiError | null>(null);
  const KINDS: Record<string, string> = { inspection: "Inspection", reparation: "Réparation", remplacement: "Remplacement", etalonnage: "Étalonnage", incident: "Incident" };
  async function add(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget; const f = new FormData(form);
    setErr(null);
    try { await api("/prototype/maintenance", { method: "POST", body: JSON.stringify({ vehicle_id: f.get("vehicle_id"), subsystem: f.get("subsystem"), kind: f.get("kind"), description: f.get("description"), performed_at: new Date(String(f.get("performed_at"))).toISOString(), performed_by: f.get("performed_by") }) }); form.reset(); list.reload(); }
    catch (e2) { setErr(e2 as ApiError); }
  }
  return (
    <section>
      <p className="max-w-3xl text-sm text-kelp">Inspections, réparations, remplacements, étalonnages et incidents. Chaque entrée est définitive.</p>
      {list.data?.length === 0 && <p className="mt-4 text-sm text-kelp">Journal vide.</p>}
      <ul className="mt-4 text-sm">{list.data?.map((m) => <li key={m.id} className="border-t border-shelf/70 py-2"><span className="text-kelp">{formatDate(m.performed_at)} · {m.vehicle} · {m.subsystem} · {KINDS[m.kind]}</span><span className="block">{m.description}</span><span className="text-xs text-kelp">Par {m.performed_by}, saisi par {m.recorded_by}</span></li>)}</ul>
      {vehicles.data && vehicles.data.length === 0 ? <p className="mt-6 text-sm text-kelp">Le journal s’ouvrira quand un véhicule sera enregistré.</p> : (
        <details className="mt-6 text-sm"><summary className="cursor-pointer text-lagoon">Ajouter une intervention</summary>
          <form onSubmit={add} className="mt-3 grid max-w-4xl gap-3 sm:grid-cols-3">
            <label><span className="mb-1 block text-kelp">Véhicule</span><select name="vehicle_id" className="field">{vehicles.data?.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></label>
            <label><span className="mb-1 block text-kelp">Sous-système</span><input name="subsystem" required minLength={2} className="field" /></label>
            <label><span className="mb-1 block text-kelp">Type</span><select name="kind" className="field">{Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
            <label><span className="mb-1 block text-kelp">Date et heure</span><input name="performed_at" type="datetime-local" required className="field" /></label>
            <label className="sm:col-span-2"><span className="mb-1 block text-kelp">Réalisé par</span><input name="performed_by" required minLength={2} className="field" /></label>
            <label className="sm:col-span-3"><span className="mb-1 block text-kelp">Description</span><textarea name="description" required minLength={10} rows={2} className="field" /></label>
            <div className="sm:col-span-3"><button className="btn btn-primary">Enregistrer</button></div>
          </form></details>
      )}
      <Problem err={err} />
    </section>
  );
}

const TABS = [["exigences", "Exigences"], ["nomenclature", "Nomenclature et budget"], ["essais", "Essais"], ["maintenance", "Maintenance"]] as const;

function Lab() {
  const { user } = useAuth();
  const member = user?.role !== "visiteur";
  const summary = useApi<Summary>(member ? "/prototype/summary" : null);
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("exigences");
  if (!member) return <p className="text-sm text-kelp">Le laboratoire du prototype est réservé aux membres.</p>;
  return (
    <>
      <section aria-label="Avancement" className="mb-8">
        <h2 className="font-display text-xl">Avancement</h2>
        <p className="text-xs text-kelp">Déduit des exigences et des essais relus ; rien n’est coché à la main.</p>
        {summary.data ? (
          <ol className="mt-3 grid gap-2 md:grid-cols-2">{summary.data.milestones.map((m) => (
            <li key={m.label} className="flex items-start gap-3 rounded-md border border-shelf px-3 py-2 text-sm">
              <span className={`mt-1 h-2.5 w-2.5 shrink-0 rounded-full ${m.done ? "bg-lagoon" : "border border-kelp"}`} aria-label={m.done ? "atteint" : "pas encore"} />
              <span>{m.label}<span className="block text-xs text-kelp">{m.detail}</span></span>
            </li>))}</ol>
        ) : <Loading />}
      </section>
      <div role="tablist" className="mb-6 flex flex-wrap gap-1 border-b border-shelf">
        {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === k ? "border-ocean text-foam" : "border-transparent text-kelp hover:text-foam"}`}>{l}</button>)}
      </div>
      {tab === "exigences" && <Requirements onChange={summary.reload} />}
      {tab === "nomenclature" && <Components onChange={summary.reload} />}
      {tab === "essais" && <Tests onChange={summary.reload} />}
      {tab === "maintenance" && <Maintenance />}
      {summary.error && <ErrorNote message={summary.error.message} />}
    </>
  );
}

export default function PrototypePage() {
  return (
    <>
      <PageTitle title="Laboratoire du prototype" intro="Phase 5 : la construction de TAXONOMIA DEEP, de l’exigence à l’essai en mer. Exigences, pièces et coûts, essais relus, maintenance : tout est saisi par l’équipe, rien n’est pré-rempli." />
      <LoginRequired what="Le laboratoire du prototype"><Lab /></LoginRequired>
    </>
  );
}
