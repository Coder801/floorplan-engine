// The frame of a point from the front, to scale, as in its hint: a lone socket, a block of sockets
// with a two-key switch and internet (the hinted point bright), a pass switch, a thermostat
import type { Meta, StoryObj } from "@storybook/react-vite";
import { DeviceFace } from ".";

const meta = {
  title: "Widgets/DeviceFace",
  component: DeviceFace,
  decorators: [(Story) => <div style={{ width: 320 }}><Story /></div>],
} satisfies Meta<typeof DeviceFace>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Socket: Story = {
  args: { block: { posts: 1, x: 400, y: 300, wall: "w1", length: 3200, items: [{ type: "socket", posts: 1, own: true }] } },
};

export const Block: Story = {
  args: { block: { posts: 4, x: 1200, y: 900, wall: "w1", length: 4100, items: [
    { type: "switch", posts: 1, own: false, keys: 2 }, { type: "socket", posts: 2, own: true }, { type: "data", posts: 1, own: false },
  ] } },
};

export const DeepPassSwitch: Story = {
  args: { block: { posts: 1, x: 150, y: 900, wall: "w1", items: [{ type: "pass_switch", posts: 1, own: true }] } },
};

export const Thermostat: Story = {
  args: { block: { posts: 2, x: 600, y: 1300, wall: "w1", items: [
    { type: "thermostat", posts: 1, own: true }, { type: "tv", posts: 1, own: false },
  ] } },
};

export const Dark: Story = { ...Block, globals: { theme: "dark" } };

export const English: Story = { ...Block, globals: { lang: "en" } };
