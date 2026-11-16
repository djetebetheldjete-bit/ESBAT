"use client";

import { useState } from "react";

/** Bouton qui demande une justification écrite (10 caractères au moins) avant d'agir. */
export default function NoteAction({ label, prompt, primary = false, disabled, onConfirm }: {
  label: string; prompt: string; primary?: boolean; disabled?: boolean; onConfirm: (note: string) => Promise<boolean> | void;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  if (!open) return <button className={`btn ${primary ? "btn-primary" : "btn-quiet"}`} disabled={disabled} onClick={() => setOpen(true)}>{label}</button>;
  return (
    <form className="flex w-full flex-wrap items-start gap-2" onSubmit={async (e) => { e.preventDefault(); if ((await onConfirm(note.trim())) !== false) { setOpen(false); setNote(""); } }}>
      <label className="min-w-72 flex-1"><span className="mb-1 block text-xs text-kelp">{prompt}</span>
        <textarea autoFocus required minLength={10} maxLength={3000} rows={2} className="field" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="flex gap-2 pt-5"><button className={`btn ${primary ? "btn-primary" : "btn-quiet"}`} disabled={disabled}>{label}</button>
        <button type="button" className="btn btn-quiet" onClick={() => setOpen(false)}>Retour</button></div>
    </form>
  );
}
