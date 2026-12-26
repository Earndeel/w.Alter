import { useCallback, useEffect, useMemo, useState } from "react";
import { api, type CardDetail, type DocInfo, type Projects, type Summary, type VisionComponent } from "./api";
import { CardPanel } from "./components/CardPanel";
import { CommandK } from "./components/CommandK";
import { NewMission } from "./components/NewMission";
import { Sidebar, type View } from "./components/Sidebar";
import { embedded, postNav, usePortal, type NavItem } from "./embed";
import { Board } from "./views/Board";
import { Cards } from "./views/Cards";
import { Decisions } from "./views/Decisions";
import { Doc, DocOutline } from "./views/Doc";
import { Home } from "./views/Home";
import { Inbox } from "./views/Inbox";
import { Project } from "./views/Project";
import { Today } from "./views/Today";
import { Vision } from "./views/Vision";
import { useStream } from "./api";

/** Route in the hash: #/<view>?a=<arg>&n=<anchor>&s=<selected card>&t=<tab>&by=module&r=1 */
type Route = { view: View; arg?: string; anchor?: string; sel?: string; tab?: "overview" | "board";
               by?: "status" | "module"; replaced?: boolean };
const VIEWS: View[] = ["home", "board", "inbox", "today", "project", "cards", "decisions", "vision", "doc"];
const REFERENCE: View[] = ["cards", "decisions", "vision", "doc"];

function parse(hash: string): Route {
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const p = new URLSearchParams(query);
  const view = (VIEWS as string[]).includes(path) ? (path as View) : "home";
  return { view, arg: p.get("a") ?? undefined, anchor: p.get("n") ?? undefined, sel: p.get("s") ?? undefined,
           tab: p.get("t") === "board" ? "board" : "overview",
           by: p.get("by") === "module" ? "module" : "status", replaced: p.get("r") === "1" };
}

function format(r: Route): string {
  const p = new URLSearchParams();
  if (r.arg) p.set("a", r.arg);
  if (r.anchor) p.set("n", r.anchor);
  if (r.sel) p.set("s", r.sel);
  if (r.tab === "board") p.set("t", "board");
  if (r.by === "module") p.set("by", "module");
  if (r.replaced) p.set("r", "1");
  const q = p.toString();
  return `#/${r.view}${q ? "?" + q : ""}`;
}

const TITLE: Partial<Record<View, string>> = { home: "Accueil", board: "Toutes les missions", inbox: "À toi de jouer",
  today: "Aujourd'hui", cards: "Référence Walter", decisions: "Référence Walter", vision: "Référence Walter",
  doc: "Document" };
const MAIN_DOCS: [string, string][] = [["vision", "VISION"], ["decisions", "DECISIONS"], ["v1", "V1"],
                                       ["architecture", "ARCHITECTURE"], ["runbook", "RUNBOOK"]];

export function App() {
  const [route, setRoute] = useState<Route>(() => parse(location.hash));
  const [tick, setTick] = useState(0);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [projects, setProjects] = useState<Projects | null>(null);
  const [docs, setDocs] = useState<DocInfo[]>([]);
  const [vision, setVision] = useState<VisionComponent[]>([]);
  const [card, setCard] = useState<CardDetail | null>(null);
  const [search, setSearch] = useState<string | null>(null);
  const [creating, setCreating] = useState<string | null>(null);   // project slug ("" = none) of « Nouvelle mission »

  useEffect(() => {
    const on = () => setRoute(parse(location.hash));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = useCallback((r: Route) => { location.hash = format(r); }, []);

  useStream(() => setTick((t) => t + 1));
  useEffect(() => {
    api.summary().then(setSummary).catch(() => {});
    api.projects().then(setProjects).catch(() => {});
    api.docs().then(setDocs).catch(() => {});
    api.vision().then(setVision).catch(() => {});
  }, [tick]);
  useEffect(() => {        // the live state moves without a board write (an agent's turn): refresh every 30 s
    const t = setInterval(() => setTick((x) => x + 1), 30000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    if (!route.sel) { setCard(null); return; }
    api.card(route.sel).then(setCard).catch(() => setCard(null));
  }, [route.sel, tick]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearch((s) => (s === null ? "" : null)); }
      else if (e.key === "Escape" && search === null && !creating) go({ ...route, sel: undefined });
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [route, search, creating, go]);

  const active = route.view === "project" ? `p:${route.arg}` : REFERENCE.includes(route.view) ? "ref" : route.view;
  const items = useMemo<NavItem[]>(() => {
    const ps = projects?.projects ?? [];
    const out: NavItem[] = [
      { id: "home", label: "Accueil", icon: "home" },
      { id: "board", label: "Toutes les missions", icon: "board", count: projects?.totals.open || "" },
      { id: "inbox", label: "À toi de jouer", icon: "inbox", count: summary?.inbox || "" },
      { id: "today", label: "Aujourd'hui", icon: "today" },
    ];
    if (ps.length) out.push({ id: "h:projects", label: "Projets", heading: true });
    for (const p of ps) {
      out.push({ id: `p:${p.slug}`, label: p.name, icon: "project", tone: p.state,
                 count: p.state === "live" ? "en direct" : p.progress != null ? `${p.progress} %` : "" });
    }
    out.push({ id: "h:ref", label: "Walter", heading: true });
    out.push({ id: "ref", label: "Référence Walter", icon: "decisions", count: summary?.decisions || "" });
    return out;
  }, [projects, summary]);
  useEffect(() => { postNav(items, active); }, [items, active]);

  const goNav = useCallback((id: string) => {
    if (id.startsWith("p:")) go({ view: "project", arg: id.slice(2) });
    else if (id === "ref") go({ view: "decisions" });
    else if ((VIEWS as string[]).includes(id)) go({ view: id as View });
  }, [go]);
  usePortal(goNav, (q) => setSearch(q.trim() ? q : null));

  const select = (ref: string) => go({ ...route, sel: ref });
  const openCard = (ref: string) => go({ ...(route.view === "doc" ? { view: "cards" as View } : route), sel: ref });
  const openDoc = (path: string, anchor?: string) => go({ view: "doc", arg: path, anchor });
  const openProject = (slug: string) => go({ view: "project", arg: slug });
  const changed = () => setTick((t) => t + 1);
  const actions = !!summary?.actions;
  const projectName = projects?.projects.find((p) => p.slug === route.arg)?.name;

  const refTabs: [string, boolean, () => void][] = REFERENCE.includes(route.view) ? [
    ["Chantiers", route.view === "cards", () => go({ view: "cards" })],
    ["Décisions", route.view === "decisions", () => go({ view: "decisions" })],
    ["Carte de la vision", route.view === "vision", () => go({ view: "vision" })],
  ] : [];
  const subTabs: [string, boolean, () => void][] = route.view === "cards"
    ? [["Par état", route.by !== "module", () => go({ ...route, by: "status" })],
       ["Par module", route.by === "module", () => go({ ...route, by: "module" })]]
    : route.view === "decisions"
    ? [["Toutes", !route.replaced, () => go({ ...route, replaced: false })],
       ["Remplacées", !!route.replaced, () => go({ ...route, replaced: true })]]
    : [];
  const doc = route.view === "doc" ? docs.find((d) => d.path === route.arg) : undefined;
  const heading = route.view === "project" ? null
    : route.view === "doc" ? (route.arg === "reports" ? "Rapports" : doc?.title ?? "Document") : TITLE[route.view];

  return (
    <div className={`grid h-screen bg-black text-[13px] text-text ${embedded ? "grid-cols-[1fr]" : "grid-cols-[240px_1fr]"}`}>
      {!embedded && <Sidebar items={items} active={active} onGo={goNav} onSearch={() => setSearch("")} />}
      <main className="relative flex min-w-0 flex-col overflow-hidden">
        {heading && (
          <div className="flex flex-wrap items-center gap-2 px-6 pb-1 pt-4">
            <h1 className="mr-2 text-[18px] text-bright">{heading}</h1>
            {[...refTabs, ...subTabs].map(([label, on, click], i) => (
              <button key={label} type="button" onClick={click}
                className={`rounded-full px-3 py-1 text-xs ${on ? "bg-card2 text-bright" : "text-muted hover:text-bright"} ${i === refTabs.length && refTabs.length ? "ml-3" : ""}`}>
                {label}
              </button>
            ))}
            {route.view === "board" && (
              <select aria-label="Filtrer par projet" value={route.arg ?? ""} onChange={(e) => go({ view: "board", arg: e.target.value || undefined })}
                className="rounded-full bg-card px-3 py-1 text-xs text-soft focus:outline-none">
                <option value="">Tous les projets</option>
                {(projects?.projects ?? []).map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
              </select>
            )}
            {(route.view === "board" || route.view === "home") && actions && (
              <button type="button" onClick={() => setCreating(route.view === "board" ? route.arg ?? "" : "")}
                className="ml-auto rounded-full bg-card2 px-3 py-1 text-xs text-soft hover:text-bright">+ Nouvelle mission</button>
            )}
            {REFERENCE.includes(route.view) && (
              <span className="ml-auto flex gap-1">
                {MAIN_DOCS.map(([kind, label]) => {
                  const d = docs.find((x) => x.kind === kind);
                  return d ? <button key={kind} type="button" onClick={() => openDoc(d.path)}
                    className={`rounded-full px-2.5 py-1 text-[11px] ${route.view === "doc" && route.arg === d.path ? "bg-card2 text-bright" : "text-faint hover:text-soft"}`}>{label}</button> : null;
                })}
                {docs.some((d) => d.kind === "report") && <button type="button" onClick={() => openDoc("reports")}
                  className="rounded-full px-2.5 py-1 text-[11px] text-faint hover:text-soft">Rapports</button>}
              </span>
            )}
          </div>
        )}
        {summary?.pause && (route.view === "home" || route.view === "inbox") && (
          <p className="mx-6 mt-2 rounded-xl bg-[#2a2418] px-3 py-2 text-xs text-wait">
            La lecture des sessions est en pause (compte Claude indisponible ou à sa limite) : les nouvelles missions et
            leurs étapes n'arrivent plus. Le fil en direct, lui, continue.
          </p>
        )}
        <div className="min-h-0 flex-1 overflow-auto">
          {route.view === "home" && <Home tick={tick} onProject={openProject} onSelect={select} />}
          {route.view === "board" && <Board tick={tick} project={route.arg} actions={actions} onSelect={select}
                                            onChanged={changed} onNew={() => setCreating(route.arg ?? "")} />}
          {route.view === "project" && route.arg &&
            <Project slug={route.arg} tick={tick} tab={route.tab ?? "overview"} actions={actions} selected={route.sel}
                     onTab={(t) => go({ ...route, tab: t, sel: undefined })} onSelect={select} onChanged={changed}
                     onNew={() => setCreating(route.arg ?? "")} onOpenDoc={openDoc} />}
          {route.view === "inbox" && <div className="mx-auto max-w-[1000px] px-4 py-3"><Inbox tick={tick} selected={route.sel} summary={null} onSelect={select} /></div>}
          {route.view === "today" && <div className="mx-auto max-w-[1000px] px-4 py-3"><Today tick={tick} onSelect={select} /></div>}
          {route.view === "cards" && <Cards tick={tick} selected={route.sel} by={route.by ?? "status"} filter={route.arg} onSelect={select} />}
          {route.view === "decisions" && <Decisions tick={tick} replacedOnly={!!route.replaced} onOpenDoc={openDoc} />}
          {route.view === "vision" && <Vision vision={vision} onModule={(m) => go({ view: "cards", arg: m })} />}
          {route.view === "doc" && route.arg && (
            <div className="grid grid-cols-[minmax(0,1fr)_260px] gap-4 px-6 py-3">
              <Doc path={route.arg} anchor={route.anchor} docs={docs} onOpenDoc={openDoc} />
              {route.arg !== "reports" && <div className="hidden lg:block"><DocOutline path={route.arg} docs={docs} onOpenDoc={openDoc} /></div>}
            </div>
          )}
        </div>
        {card && (
          <>
            <button type="button" aria-label="Fermer la mission" onClick={() => go({ ...route, sel: undefined })}
              className="absolute inset-0 z-[5] cursor-default bg-black/40 lg:hidden" />
            <aside className="absolute inset-y-0 right-0 z-10 w-[min(440px,100%)] overflow-auto bg-[#1b1b1b] px-5 py-4 shadow-[-12px_0_32px_rgba(0,0,0,.45)]">
              <button type="button" onClick={() => go({ ...route, sel: undefined })} aria-label="Fermer"
                className="float-right -mr-1 -mt-1 rounded-full px-2 py-0.5 text-lg text-faint hover:bg-card2 hover:text-bright">×</button>
              <CardPanel card={card} ownerName={summary?.owner_name ?? ""} onOpenDoc={openDoc} onOpenCard={openCard}
                         actions={actions} onChanged={changed} projects={projects?.projects ?? []}
                         onOpenProject={openProject} tick={tick} />
            </aside>
          </>
        )}
      </main>
      <CommandK open={search !== null} initial={search ?? ""} docs={docs} onClose={() => setSearch(null)}
                onOpenCard={(r) => { setSearch(null); openCard(r); }} onOpenDoc={(p, a) => { setSearch(null); openDoc(p, a); }} />
      {creating !== null && (
        <NewMission projects={projects?.projects ?? []} project={creating || undefined} onClose={() => setCreating(null)}
                    onCreated={(ref) => { setCreating(null); changed(); go({ ...route, sel: ref }); }} />
      )}
      {projectName && <title>{projectName}</title>}
    </div>
  );
}
