import type { ReactNode } from "react";

/** An information card of the mission panel, in the Portal look (#212121 card, 2026-12-14). */
export function Box({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="my-2.5 rounded-2xl bg-card px-3.5 py-3">
      <h3 className="mb-1.5 text-xs text-faint">{title}</h3>
      {children}
    </section>
  );
}
