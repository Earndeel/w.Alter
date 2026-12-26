import { useEffect, useState } from "react";
import { api, type ProjectDetail } from "../api";
import { LiveFeed, Panel, Pill, Progress, StateDot, STATE_LABEL } from "../components/Bits";
import { MissionRow } from "../components/MissionRow";
import { ago, ddmm } from "../labels";
import { Board } from "./Board";

const ORDER = ["waiting_owner", "in_progress", "paused", "done"] as const;
const GROUP: Record<string, string> = { waiting_owner: "Attend ton accord", in_progress: "En cours", paused: "À lancer · en pause", done: "Terminées" };

export function Project({ slug, tick, tab, actions, selected, onTab, onSelect, onChanged, onNew, onOpenDoc }: {
  slug: string; tick: number; tab: "overview" | "board"; actions: boolean; selected?: string;
  onTab: (t: "overview" | "board") => void; onSelect: (ref: string) => void; onChanged: () => void; onNew: () => void;
  onOpenDoc: (path: string, anchor?: string) => void }) {
  const [p, setP] = useState<ProjectDetail | null>(null);
  const [missing, setMissing] = useState(false);
  const [copied, setCopied] = useState(false);
  const [showDone, setShowDone] = useState(false);
  useEffect(() => {
    setMissing(false);
    api.project(slug).then(setP).catch(() => setMissing(true));
  }, [slug, tick]);
  if (missing) return <p className="p-6 text-faint">Projet introuvable.</p>;
  if (!p || p.slug !== slug) return <p className="p-6 text-faint">Chargement…</p>;
  const tone = p.state === "wait" ? "wait" : p.state === "idle" ? "idle" : "blue";
  const copy = () => { if (p.path) navigator.clipboard?.writeText(p.path).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }); };
  const doneCount = p.missions.filter((m) => m.status === "done").length;

  return (
    <div className="mx-auto max-w-[1180px] px-6 py-5">
      <div className="mb-1 flex flex-wrap items-center gap-2">
        <h1 className="text-[20px] text-bright">{p.name}</h1>
        {p.client && p.client !== p.name && <span className="text-sm text-faint">{p.client}</span>}
        <span className="ml-auto flex flex-wrap gap-1.5">
          {p.live > 0 && <Pill tone="blue"><StateDot state="live" />{p.live} agent{p.live > 1 ? "s" : ""} au travail</Pill>}
          {p.counts.waiting_owner > 0 && <Pill tone="wait">{p.counts.waiting_owner} attend{p.counts.waiting_owner > 1 ? "ent" : ""} ton accord</Pill>}
          {p.live === 0 && p.counts.waiting_owner === 0 && <Pill><StateDot state={p.state} />{STATE_LABEL[p.state]}</Pill>}
        </span>
      </div>
      {p.description && <p className="mb-3 max-w-[760px] text-[13px] text-muted">{p.description}</p>}
      <div className="mb-4 flex items-center gap-3">
        <div className="flex-1"><Progress value={p.progress} tone={tone} /></div>
        <span className="text-[13px] text-bright">{p.progress != null ? `${p.progress} %` : "—"}</span>
      </div>
      <div className="mb-4 flex items-center gap-1">
        {(["overview", "board"] as const).map((t) => (
          <button key={t} type="button" onClick={() => onTab(t)}
            className={`rounded-full px-3 py-1 text-xs ${tab === t ? "bg-card2 text-bright" : "text-muted hover:text-bright"}`}>
            {t === "overview" ? "Vue d'ensemble" : "Kanban"}
          </button>
        ))}
        {actions && (
          <button type="button" onClick={onNew} className="ml-auto rounded-full bg-card2 px-3 py-1 text-xs text-soft hover:text-bright">
            + Nouvelle mission
          </button>
        )}
      </div>

      {tab === "board" ? (
        <div className="-mx-5"><Board tick={tick} project={slug} actions={actions} onSelect={onSelect} onChanged={onChanged} onNew={onNew} /></div>
      ) : (
        <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_300px] xl:grid-cols-[minmax(0,1fr)_360px]">
          <div className="min-w-0 space-y-4">
            <Panel title="Missions" right={<span className="text-[11px] text-faint">{p.missions.length - doneCount} ouvertes · {doneCount} terminées</span>}>
              {p.missions.length === 0 && <p className="text-xs text-faint">Aucune mission pour l'instant.</p>}
              {ORDER.map((k) => {
                const ms = p.missions.filter((m) => m.status === k);
                if (!ms.length || (k === "done" && !showDone && ms.length > 3 && p.missions.length > ms.length)) {
                  return k === "done" && ms.length ? (
                    <button key={k} type="button" onClick={() => setShowDone(true)} className="mt-2 px-3 text-[11px] text-faint hover:text-soft">
                      Voir les {ms.length} missions terminées
                    </button>
                  ) : null;
                }
                return (
                  <div key={k} className="mt-2 first:mt-0">
                    <div className={`px-3 pb-1 text-[11px] ${k === "waiting_owner" ? "text-wait" : "text-faint"}`}>{GROUP[k]}</div>
                    <div className="space-y-0.5">
                      {ms.map((m) => <MissionRow key={m.ref} card={{ ...m, live: p.live_sessions.some((l) => l.ref === m.ref) }}
                                                 selected={m.ref === selected} onSelect={onSelect} />)}
                    </div>
                  </div>
                );
              })}
            </Panel>
            {p.decisions.length > 0 && (
              <Panel title="Décisions prises">
                {p.decisions.map((d) => (
                  <button key={d.anchor} type="button" onClick={() => onOpenDoc(d.doc_path, d.anchor)}
                    className="flex w-full gap-2 py-1 text-left text-xs hover:text-bright">
                    <span className="shrink-0 text-faint">{ddmm(d.date)}</span><span className="text-muted">{d.title}</span>
                  </button>
                ))}
              </Panel>
            )}
          </div>
          <div className="space-y-4">
            <Panel title="En direct">
              <LiveFeed project={slug} tick={tick} onOpen={onSelect} empty="Aucun agent ne travaille sur ce projet en ce moment." />
            </Panel>
            {(p.path || p.github) && (
              <Panel title="Accès rapides">
                <div className="flex flex-wrap gap-1.5">
                  {p.github && <a href={p.github} target="_blank" rel="noreferrer"
                    className="rounded-full bg-card2 px-2.5 py-1 text-[11px] text-soft hover:text-bright">GitHub ↗</a>}
                  {p.path && <button type="button" onClick={copy} title={p.path}
                    className="rounded-full bg-card2 px-2.5 py-1 text-[11px] text-soft hover:text-bright">
                    {copied ? "Chemin copié" : `Dossier ${p.path}`}</button>}
                </div>
              </Panel>
            )}
            <Panel title="Activité récente">
              {p.activity.length === 0 && <p className="text-xs text-faint">Rien encore.</p>}
              {p.activity.slice(0, 12).map((a, i) => (
                <button key={i} type="button" onClick={() => onSelect(a.ref)}
                  className="grid w-full grid-cols-[44px_1fr] gap-2 py-1 text-left text-xs hover:text-bright">
                  <span className="text-faint">{ago(a.at)}</span>
                  <span className="truncate text-muted" title={a.title}>{a.title} <span className="text-faint">· {a.text.replace(/^W-\d+\s*/, "")}</span></span>
                </button>
              ))}
            </Panel>
          </div>
        </div>
      )}
    </div>
  );
}
