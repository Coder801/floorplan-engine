// The panel of a new note over the side panel (it opens where the notes mode clicked a point or a
// wall; the anchor stays locked while it is open): sent — after a short wait it slides out; a
// refusal of the server; a wall; dark and English
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useEffect } from "react";
import type { NoteDraft } from "@/shared/notes";
import { view } from "@/shared/store";
import { note } from "@/shared/testData";
import { NoteComposer } from ".";

const point: NoteDraft = { key: "point:kitchen_socket_1", sheet: "electrical", at: { plan: [1200, 2400] }, x: 120, y: 90 };
const wall: NoteDraft = { key: "wall:kitchen.w2", sheet: "elevations", at: { wall: "kitchen.w2", x: 1500, y: 1100 }, x: 200, y: 140 };
const titles: Record<string, string> = { [point.key]: "Розетка 2-постовая · Кухня", [wall.key]: "Кухня · стена w2" };

const meta = {
  title: "Widgets/NoteComposer",
  component: NoteComposer,
  args: {
    projectKey: "kv42", titleOf: (k: string) => titles[k] ?? k, onCreated: () => {},
    api: { list: async () => ({ notes: [], waiting_for_you: 0 }), redraw: async () => ({ state: "idle" as const, version: null, build: null, error: null, applied: 0 }),
           redrawStatus: async () => ({ state: "idle" as const, version: null, build: null, error: null, applied: 0 }),
           create: () => new Promise((r) => setTimeout(() => r(note()), 600)) },
  },
  parameters: { draft: point },
  // The side panel the panel slides over: a column on the right of the drawing
  decorators: [(Story, ctx) => {
    const draft = (ctx.parameters.draft as NoteDraft | undefined) ?? point;
    useEffect(() => { view.set({ noteMode: true, noteDraft: draft }); return () => view.set({ noteMode: false, noteDraft: null }); }, [draft]);
    return (
      <div style={{ display: "grid", gridTemplateColumns: "1fr 360px", height: 480, border: "1px solid var(--line)" }}>
        <div style={{ background: "var(--paper)" }} />
        <aside style={{ position: "relative", overflow: "hidden", background: "var(--panel)", borderLeft: "1px solid var(--line)" }}><Story /></aside>
      </div>
    );
  }],
} satisfies Meta<typeof NoteComposer>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Default: Story = {};
export const Wall: Story = { parameters: { draft: wall } };
export const Refused: Story = {
  args: {
    api: { ...meta.args.api, create: async () => { throw new Error("anchor_key: элемента «point:kitchen_socket_1» нет на чертеже последней сборки"); } },
  },
};
export const Dark: Story = { globals: { theme: "dark" } };
export const English: Story = { globals: { lang: "en" } };
