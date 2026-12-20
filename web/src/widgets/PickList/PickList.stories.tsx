// Chooser of the lines under the cursor over a blank drawing area: at the cursor (only shows, the
// first lit, "click to choose"), held after a click (rows are buttons: hover lights, a click logs
// the line in Actions; ↑/↓ and Enter), eight cables with "2 more", a ceiling view's lanes, the
// simple interface mode, dark and English
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useEffect } from "react";
import { PageIndex } from "@/shared/page";
import { view } from "@/shared/store";
import { PickList } from ".";
import { ceilingPage, COLORS, stackKeys, wiringPage } from "./mock";

const wiring = wiringPage();
const ceiling = ceilingPage();

const meta = {
  title: "Widgets/PickList",
  component: PickList,
  args: { index: new PageIndex(wiring), page: wiring, colors: COLORS, onPick: () => {} },
  parameters: { keys: stackKeys(4), held: true, cables: true },
  decorators: [(Story, ctx) => {
    const { keys, held, cables } = ctx.parameters as { keys: string[]; held: boolean; cables: boolean };
    useEffect(() => {
      view.set({ cables, hover: keys[0], pick: { keys, x: 60, y: 40, held } });
      return () => view.set({ cables: true, hover: null, pick: null });
    }, [keys, held, cables]);
    return <div style={{ position: "relative", height: 360, background: "var(--paper)", border: "1px solid var(--line)" }}><Story /></div>;
  }],
} satisfies Meta<typeof PickList>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Held: Story = {};
export const AtCursor: Story = { parameters: { held: false } };
export const More: Story = { parameters: { keys: stackKeys(8) } };
export const MoreAtCursor: Story = { parameters: { keys: stackKeys(8), held: false } };
export const Ceiling: Story = {
  args: { index: new PageIndex(ceiling), page: ceiling, colors: {} },
  parameters: { keys: ["lane:k.ceiling.wire_68", "lane:k.ceiling.wire_70"] },
};
export const Simple: Story = { parameters: { cables: false } };
export const Dark: Story = { globals: { theme: "dark" } };
export const English: Story = { globals: { lang: "en" } };
