// Pass drawing as in the pinned hint (320 px card): over a door with two sleeves, an assumed wall,
// low voltage without the wall thickness, dark and English
import type { Meta, StoryObj } from "@storybook/react-vite";
import { PassScheme } from ".";
import { COLORS, doorPass, lowPass } from "./mock";

const meta = {
  title: "Widgets/PassScheme",
  component: PassScheme,
  args: { sleeves: doorPass(), colors: COLORS },
  decorators: [(Story) => <div style={{ width: 276, padding: 12, border: "1px solid var(--line)", background: "var(--raise)" }}><Story /></div>],
} satisfies Meta<typeof PassScheme>;

export default meta;
type Story = StoryObj<typeof meta>;

export const OverDoor: Story = {};

export const AssumedWall: Story = { args: { sleeves: doorPass({ wall_assumed: true, wall_mm: 380 }) } };

export const LowVoltage: Story = { args: { sleeves: lowPass() } };

export const Dark: Story = { globals: { theme: "dark" } };

export const English: Story = { globals: { lang: "en" } };
