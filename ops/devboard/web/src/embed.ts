/** Inside the Portal (Walter Web), the page is a panel: its sections go to the Portal's own side card instead of a
 * second sidebar (protocol of portal.js, 01/12: `walter-panel-nav` up; `walter-panel-go`, `walter-panel-search` down).
 * Same origin only. */
import { useEffect, useRef } from "react";

export type NavItem = { id: string; label: string; count?: string | number; icon?: string; tone?: string; heading?: boolean };

export const embedded = (() => {
  try { return window.self !== window.top; } catch { return true; }
})();

export function postNav(items: NavItem[], active: string): void {
  if (!embedded) return;
  try {
    window.parent.postMessage({ type: "walter-panel-nav", items, active, placeholder: "Rechercher une mission" },
                              location.origin);
  } catch { /* not reachable: the page still works on its own */ }
}

export function usePortal(onGo: (id: string) => void, onSearch: (q: string) => void): void {
  const go = useRef(onGo), search = useRef(onSearch);
  go.current = onGo; search.current = onSearch;
  useEffect(() => {
    if (!embedded) return;
    const on = (e: MessageEvent) => {
      if (e.origin !== location.origin || e.source !== window.parent) return;
      const m = (e.data || {}) as { type?: string; id?: string; q?: string };
      if (m.type === "walter-panel-go" && m.id) go.current(m.id);
      else if (m.type === "walter-panel-search") search.current(String(m.q ?? ""));
    };
    window.addEventListener("message", on);
    return () => window.removeEventListener("message", on);
  }, []);
}
