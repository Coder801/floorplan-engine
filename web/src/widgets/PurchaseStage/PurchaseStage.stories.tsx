// The purchase list of a project with an approved plan: a cable in coils partly bought, clips the
// client buys without a product, boxes on site, an extra material. By side: the studio edits
// everything, the client its rows, the installer the site, a viewer only reads
import type { Meta, StoryObj } from "@storybook/react-vite";
import { control, purchaseState } from "./mock";
import { PurchaseStage } from ".";

const meta = {
  title: "Widgets/PurchaseStage",
  component: PurchaseStage,
  decorators: [(Story) => <div style={{ position: "relative", height: "100vh" }}><Story /></div>],
  args: { projectKey: "demo", control: control("studio"), taskOrder: ["t1", "t2"] },
} satisfies Meta<typeof PurchaseStage>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Studio: Story = {};
export const Client: Story = { args: { control: control("client"), simple: true } };
export const Installer: Story = { args: { control: control("installer") } };
export const ReadOnly: Story = { args: { control: control(null) } };
export const NoPlan: Story = { args: { control: control("studio", { state: purchaseState({ plan_state: null, rows: [], extra: [] }) }) } };
export const Loading: Story = { args: { control: control("studio", { state: null }) } };
export const Refused: Story = { args: { control: control("client", { error: "reserve: это поле правит студия" }) } };
export const Dark: Story = { globals: { theme: "dark" } };
export const Ukrainian: Story = { globals: { lang: "uk" } };
