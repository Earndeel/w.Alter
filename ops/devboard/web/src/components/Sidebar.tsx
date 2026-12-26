import type { NavItem } from "../embed";

export type View = "home" | "board" | "inbox" | "today" | "project" | "cards" | "decisions" | "vision" | "doc";

const TONE: Record<string, string> = { live: "bg-ok", wait: "bg-wait", active: "bg-walter", idle: "bg-[#4a4a4a]" };

/** The board's own sidebar, only when the page is opened on its own (tailnet :3093). Inside the Portal, the same
 * items go to the Portal's side card (embed.ts). */
export function Sidebar({ items, active, onGo, onSearch }: { items: NavItem[]; active: string;
  onGo: (id: string) => void; onSearch: () => void }) {
  return (
    <aside className="overflow-auto bg-[#0f0f0f] px-2.5 py-3.5">
      <div className="mx-2 mb-3.5 text-[14px] text-bright">Développement</div>
      <button type="button" onClick={onSearch}
        className="mx-1 mb-3 flex w-[calc(100%-8px)] justify-between rounded-xl bg-card px-3 py-1.5 text-faint hover:text-soft">
        <span>Rechercher…</span><span>⌘K</span>
      </button>
      {items.map((it) => it.heading ? (
        <div key={it.id} className="mx-2 mb-1 mt-4 text-[11px] text-faint">{it.label}</div>
      ) : (
        <button key={it.id} type="button" onClick={() => onGo(it.id)}
          className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-[6px] text-left ${active === it.id ? "bg-card2 text-bright" : "text-soft hover:bg-card hover:text-bright"}`}>
          {it.tone && <span aria-hidden className={`inline-block h-[7px] w-[7px] shrink-0 rounded-full ${TONE[it.tone] ?? TONE.idle}`} />}
          <span className="truncate">{it.label}</span>
          {it.count !== undefined && it.count !== "" && it.count !== 0 &&
            <span className={`ml-auto shrink-0 text-[11px] ${it.id === "inbox" ? "text-wait" : "text-faint"}`}>{it.count}</span>}
        </button>
      ))}
    </aside>
  );
}
