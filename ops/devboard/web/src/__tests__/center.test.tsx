import { act, render, screen, waitFor } from "@testing-library/react";
import { MissionRow } from "../components/MissionRow";
import { StepBar } from "../components/Bits";
import { Board } from "../views/Board";
import { card } from "./fixtures";

const steps = [{ title: "Maquettes", state: "done" as const }, { title: "Page produit", state: "current" as const },
               { title: "Mise en ligne", state: "todo" as const }];

test("StepBar : un segment par étape, l'étape en cours en bleu, en ambre quand on t'attend", () => {
  const { container, rerender } = render(<StepBar steps={steps} />);
  const segs = container.querySelectorAll("i");
  expect(segs).toHaveLength(3);
  expect(segs[1]).toHaveClass("bg-walter");
  rerender(<StepBar steps={steps} waiting />);
  expect(container.querySelectorAll("i")[1]).toHaveClass("bg-[#c99a2e]");
});

test("MissionRow : une mission qui t'attend dit ce qu'on attend de toi", () => {
  render(<MissionRow card={{ ...card, status: "waiting_owner", steps }} onSelect={() => {}} />);
  expect(screen.getByText(/À toi : Page produit/)).toBeInTheDocument();
  expect(screen.getByText("1/3")).toBeInTheDocument();
});

test("Kanban : déposer une carte dans « En cours » propose de la relancer avec Walter", async () => {
  const calls: { url: string; body: string }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") { calls.push({ url, body: String(init.body) }); return new Response("{}"); }
    return new Response(JSON.stringify([
      { key: "paused", label: "À lancer · en pause", total: 1, cards: [{ ...card, ref: "W-3", title: "Fiches Instagram", status: "paused" }] },
      { key: "in_progress", label: "En cours", total: 0, cards: [] },
      { key: "waiting_owner", label: "Attend ton accord", total: 0, cards: [] },
      { key: "done", label: "Terminé", total: 0, cards: [] }]));
  }));
  const changed = vi.fn();
  const { container } = render(<Board tick={0} actions onSelect={() => {}} onChanged={changed} />);
  await waitFor(() => expect(screen.getByText("Fiches Instagram")).toBeInTheDocument());
  const col = container.querySelectorAll(".grid-cols-4 > div")[1];
  const dt = { getData: () => "W-3" } as unknown as DataTransfer;
  act(() => { col.dispatchEvent(Object.assign(new Event("drop", { bubbles: true }), { dataTransfer: dt })); });
  expect(screen.getByText(/Relancer « Fiches Instagram »/)).toBeInTheDocument();
  await act(async () => screen.getByText("Juste la marquer en cours").click());
  expect(calls[0].url).toBe("api/actions/status");
  expect(JSON.parse(calls[0].body)).toEqual({ ref: "W-3", status: "in_progress" });
  expect(changed).toHaveBeenCalled();
  vi.unstubAllGlobals();
});
