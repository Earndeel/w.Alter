import { useEffect, useState } from "react";
import { api, type Card, type Column, type Status } from "../api";
import { LiveDot, StepBar } from "../components/Bits";
import { ago } from "../labels";

const TONE: Record<string, string> = { waiting_owner: "text-wait", in_progress: "text-soft", paused: "text-soft", done: "text-soft" };

function KCard({ c, onSelect, draggable }: { c: Card; onSelect: (ref: string) => void; draggable: boolean }) {
  const waiting = c.status === "waiting_owner";
  const current = (c.steps ?? []).find((s) => s.state === "current");
  return (
    <button type="button" draggable={draggable} onClick={() => onSelect(c.ref)}
      onDragStart={(e) => { e.dataTransfer.setData("text/plain", c.ref); e.dataTransfer.effectAllowed = "move"; }}
      className={`mb-2 block w-full rounded-xl bg-card px-3 py-2.5 text-left transition-colors hover:bg-card2
        ${draggable ? "cursor-grab active:cursor-grabbing" : ""} ${waiting ? "ring-1 ring-[#4a3d1f]" : c.live ? "ring-1 ring-[#2f7cf6]/40" : ""}
        ${c.status === "done" ? "opacity-70" : ""}`}>
      <div className={`text-[12.5px] leading-snug ${c.status === "done" ? "text-muted" : "text-bright"}`}>{c.title}</div>
      {c.project_name && <div className="mt-0.5 text-[11px] text-faint">{c.project_name}</div>}
      <StepBar steps={c.steps ?? []} waiting={waiting} thin />
      <div className="flex items-center gap-1.5 text-[11px]">
        {c.live && <LiveDot />}
        <span className={`truncate ${waiting ? "text-wait" : "text-faint"}`}>
          {c.live ? "agent au travail" : waiting ? (current?.title ?? "ton accord") : current?.title ?? ""}
        </span>
        <span className="ml-auto shrink-0 text-faint">{ago(c.last_activity_at)}</span>
      </div>
    </button>
  );
}

type Move = { ref: string; title: string; to: Status };

export function Board({ tick, project, actions, onSelect, onChanged, onNew }: { tick: number; project?: string;
  actions: boolean; onSelect: (ref: string) => void; onChanged: () => void; onNew?: () => void }) {
  const [cols, setCols] = useState<Column[] | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const [move, setMove] = useState<Move | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.board(project ?? "").then(setCols).catch(() => setCols([])); }, [tick, project]);

  const drop = (to: Status, ref: string) => {
    const card = cols?.flatMap((c) => c.cards).find((c) => c.ref === ref);
    if (!card || card.status === to) return;
    setError(null);
    setMove({ ref, title: card.title, to });
  };
  const apply = async (how: "status" | "resume") => {
    if (!move) return;
    setBusy(true); setError(null);
    try {
      if (how === "resume") await api.resume(move.ref, "");
      else await api.setStatus(move.ref, move.to);
      setMove(null); onChanged();
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); }
  };

  return (
    <div className="px-5 py-4">
      {move && (
        <div role="dialog" className="mb-3 rounded-2xl bg-card px-4 py-3 text-[13px] ring-1 ring-line2">
          {move.to === "in_progress" ? (
            <>
              <p className="mb-2 text-bright">Relancer « {move.title} » ?</p>
              <p className="mb-3 text-xs text-muted">Walter reprend la mission avec tout ce que le tableau en sait, vérifie
                l'état réel puis fait ce qui reste. Il s'arrête et te demande avant tout choix important.</p>
              <div className="flex flex-wrap gap-2">
                <button type="button" disabled={busy} onClick={() => apply("resume")}
                  className="rounded-full bg-bright px-3.5 py-1 text-xs text-[#171717] hover:bg-white disabled:opacity-50">Relancer avec Walter</button>
                <button type="button" disabled={busy} onClick={() => apply("status")}
                  className="rounded-full bg-card2 px-3.5 py-1 text-xs text-soft hover:text-bright">Juste la marquer en cours</button>
                <button type="button" disabled={busy} onClick={() => setMove(null)} className="px-2 text-xs text-faint hover:text-soft">Annuler</button>
              </div>
            </>
          ) : (
            <>
              <p className="mb-3 text-bright">Déplacer « {move.title} » dans « {cols?.find((c) => c.key === move.to)?.label} » ?</p>
              <div className="flex gap-2">
                <button type="button" disabled={busy} onClick={() => apply("status")}
                  className="rounded-full bg-bright px-3.5 py-1 text-xs text-[#171717] hover:bg-white disabled:opacity-50">Déplacer</button>
                <button type="button" disabled={busy} onClick={() => setMove(null)} className="px-2 text-xs text-faint hover:text-soft">Annuler</button>
              </div>
            </>
          )}
          {error && <p className="mt-2 text-xs text-late">{error}</p>}
        </div>
      )}
      <div className="grid min-w-[760px] grid-cols-4 gap-3">
        {(cols ?? []).map((col) => (
          <div key={col.key}
            onDragOver={(e) => { if (actions) { e.preventDefault(); setOver(col.key); } }}
            onDragLeave={() => setOver((o) => (o === col.key ? null : o))}
            onDrop={(e) => { e.preventDefault(); setOver(null); drop(col.key, e.dataTransfer.getData("text/plain")); }}
            className={`min-h-[200px] rounded-2xl p-2 transition-colors ${col.key === "waiting_owner" ? "bg-[#1d1a12]" : "bg-[#1b1b1b]"} ${over === col.key ? "ring-1 ring-walter" : ""}`}>
            <div className={`flex items-center justify-between px-1.5 pb-2 pt-1 text-xs ${TONE[col.key]}`}>
              <span className="flex items-center gap-1.5">{col.key === "in_progress" && <LiveDot />}{col.label}</span>
              <span className="text-faint">{col.key === "done" ? col.cards.length : col.total}</span>
            </div>
            {col.key === "paused" && onNew && actions && (
              <button type="button" onClick={onNew}
                className="mb-2 w-full rounded-xl border border-dashed border-line2 px-3 py-2 text-left text-xs text-faint hover:border-[#444] hover:text-soft">
                + Nouvelle mission
              </button>
            )}
            {col.cards.map((c) => <KCard key={c.ref} c={c} onSelect={onSelect} draggable={actions} />)}
          </div>
        ))}
      </div>
      {!actions && <p className="mt-3 text-[11px] text-faint">Déplacer les cartes : depuis le panneau Développement du Portal.</p>}
    </div>
  );
}
