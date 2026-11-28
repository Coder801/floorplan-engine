// The band over an older revision: read only, a revision without a build the studio rebuilds (the
// modal stays 2 s), a refused rebuild; dark and Ukrainian
import type { Meta, StoryObj } from "@storybook/react-vite";
import { RevisionBanner } from ".";

const meta = {
  title: "Widgets/RevisionBanner",
  component: RevisionBanner,
  args: { name: "v1", onCurrent: () => {} },
} satisfies Meta<typeof RevisionBanner>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Default: Story = {};
export const NoBuild: Story = { args: { onBuild: () => new Promise<void>((done) => setTimeout(done, 2000)) } };
export const Refused: Story = { args: { onBuild: async () => { throw new Error("422: сборка без листов"); } } };
export const Dark: Story = { globals: { theme: "dark" } };
export const Ukrainian: Story = { globals: { lang: "uk" } };
