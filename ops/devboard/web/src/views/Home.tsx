import { useEffect, useState } from "react";
import { api, type Card, type Projects, type ProjectSummary } from "../api";
import { LiveFeed, Panel, Progress, StateDot, STATE_LABEL } from "../components/Bits";
import { MissionRow } from "../components/MissionRow";
import { ago } from "../labels";

function Metric({ label, value, tone }: { label: string; value: number | string; tone?: string }) {
  return (
    <div className="rounded-2xl bg-card px-4 py-3">
      <div className="text-[11px] text-faint">{label}</div>
      <div className={`text-[22px] leading-tight ${tone ?? "text-bright"}`}>{value}</div>
    </div>
  );
}

export function ProjectTile({ p, onOpen }: { p: ProjectSummary; onOpen: (slug: string) => void }) {
  const tone = p.state === "wait" ? "wait" : p.state === "idle" ? "idle" : "blue";
  return (
    <button type="button" onClick={() => onOpen(p.slug)}
      className={`rounded-2xl bg-card px-4 py-3 text-left transition-colors hover:bg-card2 ${p.state === "wait" ? "ring-1 ring-[#4a3d1f]" : ""}`}>
      <div className="flex items-center gap-2">
        <StateDot state={p.state} />
        <span className="truncate text-[14px] text-bright">{p.name}</span>
        {p.client && p.client !== p.name && <span className="truncate text-[11px] text-faint">{p.client}</span>}
        <span className="ml-auto text-[12px] text-muted">{p.progress != null ? `${p.progress} %` : ""}</span>
      </div>
      <div className="my-2.5"><Progress value={p.progress} tone={tone} /></div>
      <div className="flex justify-between gap-2 text-[11px]">
        <span className={`truncate ${p.state === "wait" ? "text-wait" : "text-muted"}`}>
          {p.next ? (p.next.status === "waiting_owner" ? "Attend : " : "") + p.next.title : STATE_LABEL[p.state]}
        </span>
        <span className="shrink-0 text-faint">{p.last_activity_at ? ago(p.last_activity_at) : ""}</span>
      </div>
    </button>
  );
}

export function Home({ tick, onProject, onSelect }: { tick: number; onProject: (slug: string) => void;
  onSelect: (ref: string) => void }) {
  const [data, setData] = useState<Projects | null>(null);
  const [waiting, setWaiting] = useState<Card[]>([]);
  useEffect(() => {
    api.projects().then(setData).catch(() => {});
    api.board().then((cols) => setWaiting(cols.find((c) => c.key === "waiting_owner")?.cards ?? [])).catch(() => {});
  }, [tick]);
  if (!data) return <p className="p-6 text-faint">Chargement…</p>;
  const active = data.projects.filter((p) => p.state !== "idle");
  const calm = data.projects.filter((p) => p.state === "idle");
  return (
    <div className="mx-auto max-w-[1180px] px-6 py-5">
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Metric label="Projets actifs" value={data.totals.active} />
        <Metric label="Agents au travail" value={data.totals.live} tone={data.totals.live ? "text-ok" : "text-bright"} />
        <Metric label="Attendent ton accord" value={data.totals.waiting} tone={data.totals.waiting ? "text-wait" : "text-bright"} />
        <Metric label="Missions ouvertes" value={data.totals.open} />
      </div>
      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_300px] xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-4">
          {waiting.length > 0 && (
            <Panel title="À toi de jouer">
              <div className="space-y-1">
                {waiting.slice(0, 6).map((c) => <MissionRow key={c.ref} card={c} onSelect={onSelect} showProject />)}
              </div>
              {waiting.length > 6 && <p className="mt-1 px-3 text-[11px] text-faint">+ {waiting.length - 6} autres</p>}
            </Panel>
          )}
          <div>
            <h3 className="mb-2 px-1 text-xs text-faint">Projets en mouvement</h3>
            {active.length === 0 && <p className="px-1 text-xs text-faint">Aucun projet ne bouge en ce moment.</p>}
            <div className="grid gap-3 sm:grid-cols-2">
              {active.map((p) => <ProjectTile key={p.slug} p={p} onOpen={onProject} />)}
            </div>
          </div>
          {calm.length > 0 && (
            <div>
              <h3 className="mb-2 px-1 text-xs text-faint">Au calme</h3>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {calm.map((p) => <ProjectTile key={p.slug} p={p} onOpen={onProject} />)}
              </div>
            </div>
          )}
          {data.others.length > 0 && (
            <p className="px-1 text-[11px] text-faint">
              Sans mission pour l'instant : {data.others.map((o) => o.name).join(", ")}.
            </p>
          )}
        </div>
        <div className="space-y-4">
          <Panel title="En direct">
            <LiveFeed tick={tick} onOpen={onSelect} />
          </Panel>
        </div>
      </div>
    </div>
  );
}
