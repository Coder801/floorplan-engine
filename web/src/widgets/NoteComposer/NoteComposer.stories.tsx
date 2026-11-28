// The note field at the click over the drawing area (it opens where the notes mode clicked a point
// or a wall): sent — after a short wait it closes; a refusal of the server; dark and English
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useEffect } from "react";
import { view } from "@/shared/store";
import { note } from "@/shared/testData";
import { NoteComposer } from ".";

const draft = { key: "point:kitchen_socket_1", sheet: "electrical", at: { plan: [1200, 2400] as [number, number] }, x: 120, y: 90 };

const meta = {
  title: "Widgets/NoteComposer",
  component: NoteComposer,
  args: {
    projectKey: "kv42", titleOf: () => "Розетка 2-постовая · Кухня", onCreated: () => {},
    api: { list: async () => ({ notes: [], waiting_for_you: 0 }), redraw: async () => ({ state: "idle" as const, version: null, build: null, error: null, applied: 0 }),
           redrawStatus: async () => ({ state: "idle" as const, version: null, build: null, error: null, applied: 0 }),
           create: () => new Promise((r) => setTimeout(() => r(note()), 600)) },
  },
  decorators: [(Story) => {
    useEffect(() => { view.set({ noteDraft: draft }); return () => view.set({ noteDraft: null }); }, []);
    return <div style={{ position: "relative", width: 640, height: 400, background: "var(--paper)", border: "1px solid var(--line)" }}><Story /></div>;
  }],
} satisfies Meta<typeof NoteComposer>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Default: Story = {};
export const Refused: Story = {
  args: {
    api: { ...meta.args.api, create: async () => { throw new Error("anchor_key: элемента «point:kitchen_socket_1» нет на чертеже последней сборки"); } },
  },
};
export const Dark: Story = { globals: { theme: "dark" } };
export const English: Story = { globals: { lang: "en" } };
