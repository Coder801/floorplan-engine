// The notes panel (360 px): the studio sees every side — open and waiting for it, checking by the
// AI, applied (waits for the redraw), resolved (behind «Показать закрытые»), one whose element is
// gone; the client sees its own; empty, a failed read; dark and English. Cards read through the
// fake threads API in memory (Threads/mock.ts): replies, accept and close work, nothing is sent
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import type { Project } from "@/shared/types";
import { fakeThreadsApi } from "@/widgets/Threads/mock";
import { Notes } from ".";
import { NOTES, noteList } from "./mock";

const base: Project = {
  id: "kv42", name: "kv42", title: "Квартира на Садовой", built: 1, stale: false, stages: [], open_questions: 0, preview: false,
  can: { choose_variant: true, answer: true, review: true, note: true }, report: { questions: [], issues: [] }, answers: {},
  artifact: true, dxf: null, files: [], sources: [], model: [], work: true, notes_applied: 1,
};
const titles: Record<string, string> = { "point:p1": "Розетка 2-постовая · Кухня", "wall:kitchen.w1": "Кухня — стена 1" };

type Args = Parameters<typeof Notes>[0];

function Live(args: Args) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  return <Notes {...args} drafts={drafts} onDraft={(k, text) => setDrafts((all) => ({ ...all, [k]: text }))} />;
}

const meta = {
  title: "Widgets/Notes",
  component: Notes,
  args: {
    project: base, list: noteList(), error: null, onReload: () => {}, place: { stage: "electrical", wall: null },
    titleOf: (k: string) => titles[k] ?? k, onShow: () => {},
    drafts: {}, onDraft: () => {}, api: fakeThreadsApi(NOTES.map((n) => ({ ...n, previous: [] }))),
  } as Args,
  render: (args) => <Live {...args} />,
  decorators: [(Story) => <div style={{ width: 360, height: 640, overflow: "auto", padding: 12, background: "var(--panel)" }}><Story /></div>],
} satisfies Meta<typeof Notes>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Studio: Story = {};
export const Client: Story = {
  args: {
    project: { ...base, can: { choose_variant: true, answer: true, review: false, note: true } },
    list: noteList(NOTES.filter((n) => n.audience === "client")),
  },
};
export const Empty: Story = { args: { list: noteList([]) } };
export const Loading: Story = { args: { list: null } };
export const ServerError: Story = { args: { list: null, error: "500: Internal Server Error" } };
export const Dark: Story = { globals: { theme: "dark" } };
export const English: Story = { globals: { lang: "en" } };
