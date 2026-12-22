// The place of a box as at the top of its pinned hint (320 px card): on the ceiling of a square
// room, an L-shaped corridor, a box on a wall, a room with a slanted side (from the edge), dark
// and English
import type { Meta, StoryObj } from "@storybook/react-vite";
import { BoxPlace } from ".";
import { lPlace, place } from "./mock";

const meta = {
  title: "Widgets/BoxPlace",
  component: BoxPlace,
  args: { place: place(), label: "К1" },
  decorators: [(Story) => <div style={{ width: 276, padding: 12, border: "1px solid var(--line)", background: "var(--raise)" }}><Story /></div>],
} satisfies Meta<typeof BoxPlace>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Ceiling: Story = {};

export const Corridor: Story = { args: { place: lPlace() } };

export const OnWall: Story = { args: { place: place({ surface: "wall", wall: "1.B", x: 3950, y: 1350 }) } };

export const FromEdge: Story = { args: { place: place({ x_from: null }) } };

export const Dark: Story = { globals: { theme: "dark" } };

export const English: Story = { globals: { lang: "en" } };
