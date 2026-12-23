import { useEffect, useState, type ReactNode } from "react";
import { api, type Feed, type ProjectState, type Step } from "../api";
import { ago, RUNTIME_LABEL } from "../labels";

/** A Portal card (#212121, 16 px corners). */
export function Panel({ title, right, children, className = "" }: { title?: string; right?: ReactNode;
  children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-2xl bg-card px-4 py-3.5 ${className}`}>
      {(title || right) && (
        <div className="mb-2 flex items-center justify-between gap-2">
          {title && <h3 className="text-xs text-faint">{title}</h3>}
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export function Pill({ children, tone }: { children: ReactNode; tone?: "wait" | "live" | "blue" }) {
  const t = tone === "wait" ? "bg-[#3a3220] text-wait" : tone === "blue" ? "bg-[#1e2a40] text-[#8fb8ff]" : "bg-card2 text-muted";
  return <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] ${t}`}>{children}</span>;
}

export function LiveDot() {
  return <span aria-hidden className="live-dot" />;
}

/** One segment per step: done, current (blue), to do; waiting on the owner paints the current one amber. */
export function StepBar({ steps, waiting = false, thin = false }: { steps: Step[]; waiting?: boolean; thin?: boolean }) {
  if (!steps.length) return null;
  return (
    <div className={`flex gap-[3px] ${thin ? "my-1.5" : "my-2"}`} aria-label={`${steps.filter((s) => s.state === "done").length} étapes sur ${steps.length}`}>
      {steps.map((s, i) => (
        <i key={i} title={s.title}
          className={`flex-1 rounded-sm ${thin ? "h-[3px]" : "h-1"} ${s.state === "done" ? "bg-[#3a6d55]" : s.state === "current" ? (waiting ? "bg-[#c99a2e]" : "bg-walter") : "bg-card3"}`} />
      ))}
    </div>
  );
}

export function Progress({ value, tone = "blue" }: { value: number | null; tone?: "blue" | "wait" | "idle" }) {
  const c = tone === "wait" ? "bg-[#c99a2e]" : tone === "idle" ? "bg-[#555]" : "bg-walter";
  return (
    <div className="h-1 overflow-hidden rounded-full bg-card3">
      <i className={`block h-full rounded-full ${c} transition-[width] duration-500`} style={{ width: `${value ?? 0}%` }} />
    </div>
  );
}

export const STATE_LABEL: Record<ProjectState, string> = {
  live: "agent au travail", wait: "attend ton accord", active: "en cours", idle: "calme",
};

export function StateDot({ state }: { state: ProjectState }) {
  if (state === "live") return <LiveDot />;
  const c = state === "wait" ? "bg-wait" : state === "active" ? "bg-walter" : "bg-[#4a4a4a]";
  return <span aria-hidden className={`inline-block h-[7px] w-[7px] shrink-0 rounded-full ${c}`} />;
}

/** What the agents are doing right now (walter-logs, refreshed every 5 s while something is live). */
export function LiveFeed({ project, refId, tick, empty, onOpen }: { project?: string; refId?: string; tick: number;
  empty?: string; onOpen?: (ref: string) => void }) {
  const [feed, setFeed] = useState<Feed[] | null>(null);
  useEffect(() => {
    let stop = false;
    const load = () => api.feed({ project, ref: refId }).then((f) => { if (!stop) setFeed(f); }).catch(() => {});
    load();
    const t = setInterval(load, 5000);
    return () => { stop = true; clearInterval(t); };
  }, [project, refId, tick]);
  if (!feed) return <p className="text-xs text-faint">Chargement…</p>;
  if (!feed.length) return <p className="text-xs text-faint">{empty ?? "Aucun agent ne travaille en ce moment."}</p>;
  return (
    <div className="space-y-3">
      {feed.map((s) => (
        <div key={s.session_id}>
          <div className="mb-1 flex items-center gap-2 text-xs">
            <LiveDot />
            <span className="text-soft">{RUNTIME_LABEL[s.runtime] ?? s.runtime}</span>
            {s.ref && s.card_title && !refId
              ? <button type="button" className="truncate text-bright hover:text-walter" onClick={() => onOpen?.(s.ref!)}>{s.card_title}</button>
              : !refId && <span className="text-faint">mission pas encore reconnue</span>}
            <span className="ml-auto shrink-0 text-faint">{ago(s.at)}</span>
          </div>
          {s.events.length === 0 && <p className="pl-4 text-xs text-faint">—</p>}
          {s.events.slice(0, refId ? 14 : 5).map((e, i) => (
            <div key={`${e.seq}-${i}`} className={`grid grid-cols-[44px_1fr] gap-2 rounded px-1 py-[3px] text-xs ${i === 0 ? "feed-in text-bright" : "text-muted"}`}>
              <span className="text-faint">{e.at ? new Date(e.at).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : ""}</span>
              <span className="truncate" title={e.text}>{e.text}</span>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
