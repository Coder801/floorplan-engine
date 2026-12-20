// The binding block as in a pinned hint on the rough-in sheet (320 px card): a row, a spot with
// cables split on two pads, a spot with conduit clips on the floor, a wall drop with dowel clamps
// (its button logs the elevation in Actions), a slanted row of one spot, dark and English
import type { Meta, StoryObj } from "@storybook/react-vite";
import { FixingBinding } from ".";
import { clipSpot, drop, row, spot } from "./mock";

const meta = {
  title: "Widgets/FixingBinding",
  component: FixingBinding,
  args: { fixing: spot(), onWall: () => {} },
  decorators: [(Story) => <div style={{ width: 276, padding: 12, border: "1px solid var(--line)", background: "var(--raise)" }}><Story /></div>],
} satisfies Meta<typeof FixingBinding>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Spot: Story = {};

export const Row: Story = { args: { fixing: row() } };

export const ConduitClips: Story = { args: { fixing: clipSpot({ surface: "floor" }) } };

export const WallDrop: Story = { args: { fixing: drop() } };

export const SlantedSingle: Story = { args: { fixing: row({ axis: null, step: null, count: 1 }) } };

export const Dark: Story = { globals: { theme: "dark" } };

export const English: Story = { globals: { lang: "en" } };
