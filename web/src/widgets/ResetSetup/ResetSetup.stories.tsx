// "Reset settings" without the API: the request is faked — done, nothing to reset, a refusal
import type { Meta, StoryObj } from "@storybook/react-vite";
import { ResetSetup } from ".";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

const meta = {
  title: "Widgets/ResetSetup",
  component: ResetSetup,
  args: { onClose: () => {}, onReset: async (): Promise<boolean> => { await wait(600); return true; } },
} satisfies Meta<typeof ResetSetup>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Studio: Story = {};
export const Nothing: Story = { args: { onReset: async () => false } };
export const Refused: Story = { args: { onReset: async () => { throw new Error("не хватает ввода"); } } };
export const Dark: Story = { globals: { theme: "dark" } };
