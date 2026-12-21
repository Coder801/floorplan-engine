// "The plan is from an older build" over the board: the studio's band and its dialog. Writes do
// nothing here (mock.noRun)
import type { Meta, StoryObj } from "@storybook/react-vite";
import { draftState, noRun } from "@/widgets/WorkStage/mock";
import { WorkOutdated } from ".";

const meta = {
  title: "Widgets/WorkOutdated",
  component: WorkOutdated,
  args: { state: draftState("draft", undefined, true), run: noRun, busy: false },
} satisfies Meta<typeof WorkOutdated>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Draft: Story = {};
export const Proposed: Story = { args: { state: draftState("proposed", undefined, true) } };
export const Busy: Story = { args: { busy: true } };
export const Dark: Story = { globals: { theme: "dark" } };
export const English: Story = { globals: { lang: "en" } };
