import type { Card } from "../api";
import { ago, OWNER_LABEL, STATUS_LABEL } from "../labels";
import { LiveDot, StepBar } from "./Bits";

/** A mission as a row of a Portal card: title, project, step bar, the next thing or who acts. */
export function MissionRow({ card: c, selected, onSelect, showProject = false }: { card: Card; selected?: boolean;
  onSelect: (ref: string) => void; showProject?: boolean }) {
  const waiting = c.status === "waiting_owner";
  const done = (c.steps ?? []).filter((s) => s.state === "done").length;
  const current = (c.steps ?? []).find((s) => s.state === "current");
  return (
    <button type="button" onClick={() => onSelect(c.ref)}
      className={`block w-full rounded-xl px-3 py-2.5 text-left transition-colors ${selected ? "bg-sel" : "hover:bg-card2"}`}>
      <div className="flex items-center gap-2">
        {c.live && <LiveDot />}
        <span className="truncate text-[13px] text-bright">{c.title}</span>
        {showProject && c.project_name && <span className="shrink-0 text-[11px] text-faint">{c.project_name}</span>}
        <span className="ml-auto shrink-0 text-[11px] text-faint">
          {c.steps?.length ? `${done}/${c.steps.length}` : STATUS_LABEL[c.status]?.toLowerCase()}
        </span>
      </div>
      <StepBar steps={c.steps ?? []} waiting={waiting} thin />
      <div className="flex justify-between gap-2 text-[11px]">
        <span className={`truncate ${waiting ? "text-wait" : "text-muted"}`}>
          {waiting ? "À toi : " + (current?.title ?? "ton accord") : current ? current.title : c.status === "done" ? "Terminé" : (OWNER_LABEL[c.owner ?? ""] ? `Porté par ${OWNER_LABEL[c.owner ?? ""]}` : "")}
        </span>
        <span className="shrink-0 text-faint">{ago(c.last_activity_at)}</span>
      </div>
    </button>
  );
}
