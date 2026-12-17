// ProgressBar: empty, part done, done, running (the end not known), and the dark theme
import type { Meta, StoryObj } from "@storybook/react-vite";
import { ProgressBar } from ".";

const meta = {
  title: "UI/ProgressBar",
  component: ProgressBar,
  args: { value: 0.42, label: "Загрузка файлов" },
  parameters: { layout: "padded" },
  render: (args) => <div style={{ maxWidth: 420 }}><ProgressBar {...args} /></div>,
} satisfies Meta<typeof ProgressBar>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Part: Story = {};
export const Empty: Story = { args: { value: 0 } };
export const Done: Story = { args: { value: 1 } };
export const Running: Story = { args: { value: null } };
export const All: Story = {
  render: (args) => (
    <div style={{ display: "grid", gap: 12, maxWidth: 420 }}>
      {[0, 0.15, 0.6, 1, null].map((v) => <ProgressBar key={String(v)} {...args} value={v} />)}
    </div>
  ),
};
export const Dark: Story = { ...All, globals: { theme: "dark" } };
