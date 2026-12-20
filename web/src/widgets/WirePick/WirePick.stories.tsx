// The list of cables lying one on another under the cursor (three on one pad), at the pointer of a
// 480×200 sheet; the simple interface mode and dark. A row lights its cable, a click selects it
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useEffect } from "react";
import { view } from "@/shared/store";
import { WirePick } from ".";
import { COLORS, KEYS, stackIndex } from "./mock";

const meta = {
  title: "Widgets/WirePick",
  component: WirePick,
  args: { index: stackIndex(), colors: COLORS },
  decorators: [(Story, { parameters }) => {
    useEffect(() => { view.set({ cables: !parameters.brief, wirePick: { keys: KEYS, x: 40, y: 30 } }); }, [parameters.brief]);
    return <div style={{ position: "relative", width: 480, height: 200, border: "1px solid var(--line)" }}><Story /></div>;
  }],
} satisfies Meta<typeof WirePick>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Stack: Story = {};

export const Simple: Story = { parameters: { brief: true } };

export const Dark: Story = { globals: { theme: "dark" } };
