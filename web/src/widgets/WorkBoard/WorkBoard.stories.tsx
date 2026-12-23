// The studio's board: an approved plan with tasks in every status, a draft from the estimate and
// the installer's view (no plan buttons) and the client's (the same board, nothing drags). Writes do nothing here (mock.noRun)
import type { Meta, StoryObj } from "@storybook/react-vite";
import { CLIENT, draftState, INSTALLER, noRun, workState } from "@/widgets/WorkStage/mock";
import { WorkBoard } from ".";

const meta = {
  title: "Widgets/WorkBoard",
  component: WorkBoard,
  decorators: [(Story) => <div style={{ position: "relative", height: "100vh" }}><Story /></div>],
  args: { state: workState(), run: noRun, busy: false, open: null, onOpen: () => {} },
} satisfies Meta<typeof WorkBoard>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Approved: Story = {};
export const Dark: Story = { globals: { theme: "dark" } };
export const Draft: Story = { args: { state: draftState("draft") } };
// The studio edited the draft, the latest build has another one: the band "Remake the plan"
export const Outdated: Story = { args: { state: draftState("draft", undefined, true) } };
export const OutdatedDark: Story = { args: { state: draftState("proposed", undefined, true) }, globals: { theme: "dark" } };
export const Installer: Story = { args: { state: workState({ can: INSTALLER, assignees: [] }), open: "cable" } };
export const Client: Story = { args: { state: workState({ can: CLIENT, assignees: [] }) } };
export const ClientToApprove: Story = { args: { state: draftState("proposed", CLIENT) } };
export const ClientUkrainian: Story = { args: { state: workState({ can: CLIENT, assignees: [] }) }, globals: { lang: "uk" } };
export const English: Story = { globals: { lang: "en" } };
