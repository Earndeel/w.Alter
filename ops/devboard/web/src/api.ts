import { useEffect, useRef } from "react";

export type Status = "waiting_owner" | "in_progress" | "paused" | "done" | "abandoned";
export type Flags = { late: boolean; waiting_days: number | null; stale: boolean };
export type Step = { title: string; state: "done" | "current" | "todo" };
export type Card = {
  ref: string; title: string; project?: string | null; steps?: Step[]; progress?: number | null;
  project_name?: string | null; live?: boolean; module: string | null; status: Status; owner: string | null; change: string | null;
  deadline: string | null; waiting_since: string | null; created_at: string; updated_at: string;
  last_activity_at: string; flags: Flags; component: string | null; corrected: string[];
};
export type DecisionLink = { anchor: string; date: string; title: string; quote: string | null };
export type Decision = {
  anchor: string; date: string; title: string; doc_path: string; removed: boolean;
  replaces: DecisionLink[]; replaced_by: DecisionLink[];
};
export type Evidence = { kind: string; source_ref: string; seq: number | null; quote: string | null; at: string };
export type Activity = { at: string; kind: string; source_ref: string | null; text: string; ref?: string | null;
                         title?: string | null; module?: string | null };
export type Correction = { field: string; value: unknown; reason: string | null; by: string; at: string };
export type Resume = { id: number; walter_session: string | null; note: string | null; status_before: Status;
                       status: string; outcome: Status | null; summary: string | null; started_at: string;
                       ended_at: string | null };
export type CardDetail = Card & {
  decisions: Decision[]; files: string[]; blocks: Pick<Card, "ref" | "title" | "status">[];
  blocked_by: Pick<Card, "ref" | "title" | "status">[]; evidence: Evidence[]; activity: Activity[];
  corrections: Correction[]; resumes: Resume[];
};
export type Group = { key: string; label: string; component?: string | null; cards: Card[] };
export type Summary = { inbox: number; open: number; late_or_stale: number; decisions: number; replaced: number;
                        live: number; pause: { what: string; at: string } | null; owner_name: string;
                        actions?: boolean };
export type VisionModule = { id: string; path: string; health: string | null; color: "red" | "amber" | "green" | "blue";
                             counts: Record<string, number> };
export type VisionComponent = { key: string; label: string; modules: VisionModule[] };
export type Live = { session_id: string; runtime: string; title: string | null; at: string; ref: string | null;
                     card_title: string | null; module: string | null };
export type ProjectState = "live" | "wait" | "active" | "idle";
export type ProjectSummary = {
  slug: string; name: string; client: string | null; path: string | null; description: string | null; origin: string;
  state: ProjectState; progress: number | null; counts: Record<Status, number>; live: number;
  last_activity_at: string | null; next: { ref: string; title: string; status: Status } | null;
};
export type LiveSession = { session_id: string; runtime: string; at: string; ref: string | null;
                            card_title: string | null; project: string | null };
export type Projects = { projects: ProjectSummary[]; others: { slug: string; name: string; client: string | null }[];
                         unassigned: number; totals: { active: number; waiting: number; live: number; open: number };
                         live: LiveSession[] };
export type ProjectDetail = ProjectSummary & {
  github: string | null; missions: Card[]; abandoned: number; created_at: string;
  activity: { at: string; kind: string; text: string; ref: string; title: string }[];
  decisions: { anchor: string; date: string; title: string; doc_path: string }[]; live_sessions: LiveSession[];
};
export type Column = { key: Status; label: string; cards: Card[]; total: number };
export type FeedLine = { seq: number; at: string | null; text: string };
export type Feed = LiveSession & { events: FeedLine[] };
export type DocSection = { anchor: string; heading: string; level: number; line: number };
export type DocInfo = { path: string; title: string; kind: string; mtime: string | null; sections: DocSection[] };
export type DocText = { path: string; title: string; kind: string; anchor: string | null; markdown: string };

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url, { headers: { Accept: "application/json" } });
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json() as Promise<T>;
}

/** An owner action: same-origin only (the custom header forbids a cross-site form or a simple request). */
async function act(url: string, body: Record<string, string | boolean | null>): Promise<unknown> {
  const r = await fetch(url, { method: "POST", body: JSON.stringify(body),
                               headers: { "Content-Type": "application/json", "X-Walter-Action": "1" } });
  if (!r.ok) {
    let detail = `${r.status}`;
    try { detail = ((await r.json()) as { detail?: string }).detail ?? detail; } catch { /* not JSON */ }
    throw new Error(detail);
  }
  return r.json();
}

export const api = {
  projects: () => get<Projects>("api/projects"),
  project: (slug: string) => get<ProjectDetail>(`api/projects/${slug.split("/").map(encodeURIComponent).join("/")}`),
  board: (project = "") => get<Column[]>(`api/board${project ? `?project=${encodeURIComponent(project)}` : ""}`),
  feed: (q: { project?: string; ref?: string } = {}) =>
    get<Feed[]>(`api/feed${q.ref ? `?ref=${encodeURIComponent(q.ref)}` : q.project ? `?project=${encodeURIComponent(q.project)}` : ""}`),
  setStatus: (ref: string, status: Status) => act("api/actions/status", { ref, status }),
  setProject: (ref: string, project: string | null) => act("api/actions/project", { ref, project }),
  create: (title: string, project: string | null, note: string, start: boolean) =>
    act("api/actions/create", { title, project, note, start }) as Promise<{ ref: string }>,
  newProject: (name: string, client: string) =>
    act("api/actions/new-project", { name, client }) as Promise<{ slug: string }>,
  resume: (ref: string, note: string) => act("api/actions/resume", { ref, note }),
  abandon: (ref: string, reason: string) => act("api/actions/abandon", { ref, reason }),
  summary: () => get<Summary>("api/summary"),
  inbox: () => get<Card[]>("api/inbox"),
  cards: (group: "status" | "module", q = "") =>
    get<Group[]>(`api/cards?group=${group}&q=${encodeURIComponent(q)}`),
  card: (ref: string) => get<CardDetail>(`api/cards/${encodeURIComponent(ref)}`),
  today: () => get<Activity[]>("api/today"),
  decisions: (replaced = false) => get<Decision[]>(`api/decisions${replaced ? "?replaced=1" : ""}`),
  vision: () => get<VisionComponent[]>("api/vision"),
  live: () => get<Live[]>("api/live"),
  docs: () => get<DocInfo[]>("api/docs"),
  doc: (path: string, anchor?: string) =>
    get<DocText>(`api/docs${path.split("/").map(encodeURIComponent).join("/")}` +
                 (anchor ? `?anchor=${encodeURIComponent(anchor)}` : "")),
};

/** Calls `onChange` on every `change` event of the live stream (the board was written to). */
export function useStream(onChange: () => void): void {
  const cb = useRef(onChange);
  cb.current = onChange;
  useEffect(() => {
    if (typeof EventSource === "undefined") return;
    const es = new EventSource("api/stream");
    es.addEventListener("change", () => cb.current());
    return () => es.close();
  }, []);
}
