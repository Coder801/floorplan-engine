// The client's chat button: in the header with and without waiting questions, floating on a phone
import type { Meta, StoryObj } from "@storybook/react-vite";
import { ChatButton } from "./index";

const meta = {
  title: "Widgets/ChatButton",
  component: ChatButton,
  args: { waiting: 3, open: false, onToggle: () => {} },
} satisfies Meta<typeof ChatButton>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Header: Story = {};
export const NothingWaits: Story = { args: { waiting: 0 } };
export const Floating: Story = {
  args: { floating: true },
  render: (args) => <div style={{ position: "relative", width: 360, height: 320, background: "var(--paper)" }}><ChatButton {...args} /></div>,
};
