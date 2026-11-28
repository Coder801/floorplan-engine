// The revisions next to the project name: the current state not fixed yet (the studio can fix it —
// the modal stays 2 s), a fixed one, an older revision open, the engineering details; dark and Ukrainian
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { revision, revisionList } from "@/shared/testData";
import { RevisionMenu } from ".";

const list = revisionList({
  revisions: [
    revision({ label: "Після генерації" }),
    revision({ number: 2, name: "v2", label: "Правки замовника 28.11", version: 9, author: { kind: "user", name: "Анна" } }),
    revision({ number: 3, name: "v3", label: null, version: 12, built: false, artifact: false, author: { kind: "operator", name: "" } }),
  ],
});

const meta = {
  title: "Widgets/RevisionMenu",
  component: RevisionMenu,
  args: { list, shown: null, onPick: () => {}, onFix: () => new Promise<void>((done) => setTimeout(done, 2000)) },
  // The pick is kept, as the page keeps it in the address
  render: function Render(args) {
    const [shown, setShown] = useState(args.shown);
    return <div style={{ padding: 16, minHeight: 360 }}><RevisionMenu {...args} shown={shown} onPick={setShown} /></div>;
  },
} satisfies Meta<typeof RevisionMenu>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Default: Story = {};
export const Fixed: Story = {
  args: { list: { ...list, fixed: true, revisions: list.revisions.map((r) => ({ ...r, current: r.number === 3 })) } },
};
export const OlderOpen: Story = { args: { shown: 1 } };
export const Engineering: Story = { args: { details: true } };
export const Refused: Story = { args: { onFix: async () => { throw new Error("409: версия модели 14 уже зафиксирована как v3"); } } };
export const Client: Story = { args: { list: { ...list, can_fix: false }, onFix: undefined } };
export const Dark: Story = { globals: { theme: "dark" } };
export const Ukrainian: Story = { globals: { lang: "uk" } };
