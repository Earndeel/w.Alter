import { useState } from "react";
import { api, type ProjectSummary } from "../api";

/** « Nouvelle mission » (2026-12-14): the owner writes it, in a project; optionally Walter starts it at once. */
export function NewMission({ projects, project, onClose, onCreated }: { projects: ProjectSummary[]; project?: string;
  onClose: () => void; onCreated: (ref: string) => void }) {
  const [title, setTitle] = useState("");
  const [slug, setSlug] = useState(project ?? "");
  const [note, setNote] = useState("");
  const [start, setStart] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const send = async () => {
    if (!title.trim()) { setError("Donne un titre à la mission."); return; }
    setBusy(true); setError(null);
    try {
      const r = await api.create(title.trim(), slug || null, note, start);
      onCreated(r.ref);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  };
  const field = "w-full rounded-xl bg-card2 px-3 py-2 text-[13px] text-bright placeholder:text-faint focus:outline-none focus:ring-1 focus:ring-[#444]";
  return (
    <div className="fixed inset-0 z-20 flex items-start justify-center bg-black/60 pt-[12vh]" onClick={onClose}>
      <div role="dialog" aria-label="Nouvelle mission" onClick={(e) => e.stopPropagation()}
        className="w-[min(520px,92vw)] rounded-2xl bg-card p-5 shadow-2xl ring-1 ring-line2">
        <h2 className="mb-3 text-[15px] text-bright">Nouvelle mission</h2>
        <input autoFocus value={title} onChange={(e) => { setTitle(e.target.value); setError(null); }} maxLength={200}
          placeholder="Ce qu'on veut obtenir, en une ligne" className={`${field} mb-2.5`}
          onKeyDown={(e) => { if (e.key === "Enter") send(); }} />
        <select value={slug} onChange={(e) => setSlug(e.target.value)} className={`${field} mb-2.5`} aria-label="Projet">
          <option value="">Sans projet</option>
          {projects.map((p) => <option key={p.slug} value={p.slug}>{p.client && p.client !== p.name ? `${p.client} · ` : ""}{p.name}</option>)}
        </select>
        <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={4000}
          placeholder="Consigne pour Walter (facultatif)" className={`${field} mb-2.5 resize-none`} />
        <label className="mb-3 flex items-center gap-2 text-xs text-soft">
          <input type="checkbox" checked={start} onChange={(e) => setStart(e.target.checked)} />
          Lancer tout de suite avec Walter
        </label>
        {error && <p className="mb-2 text-xs text-late">{error}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={onClose} className="rounded-full px-3.5 py-1.5 text-xs text-muted hover:text-bright">Annuler</button>
          <button type="button" disabled={busy} onClick={send}
            className="rounded-full bg-bright px-4 py-1.5 text-xs text-[#171717] hover:bg-white disabled:opacity-50">
            {busy ? "…" : start ? "Créer et lancer" : "Créer"}
          </button>
        </div>
      </div>
    </div>
  );
}
