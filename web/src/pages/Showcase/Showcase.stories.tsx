// Showcase: the landing screenshots (web/README.md "Showcase"). Each story is one shot of the
// real widget over the project fixture (scripts/showcase.py); Controls change it on the fly,
// content.ts keeps the change for `npm run shots`. Language and theme — the toolbar
import type { Meta, StoryObj } from "@storybook/react-vite";
import { WALL_MODES } from "@/shared/consts";
import { CONTENT } from "./content";
import { EstimateShot, estimateLines, estimateSections, PlanShot, planRooms, WiringShot } from ".";

const meta: Meta = {
  title: "Showcase",
  parameters: { layout: "centered" },
  globals: { lang: "uk", theme: "light" },
};
export default meta;

export const Plan: StoryObj<typeof PlanShot> = {
  render: (args) => <PlanShot {...args} />,
  args: { rooms: planRooms(), width: 820, height: 700, chrome: false },
  argTypes: { rooms: { control: "object", description: "Комнаты: название и площадь, м²" } },
};

export const Wiring3D: StoryObj<typeof WiringShot> = {
  name: "3D",
  render: (args) => <WiringShot {...args} />,
  args: { walls: "cut", width: 820, height: 650, chrome: false },
  argTypes: { walls: { control: "inline-radio", options: [...WALL_MODES], description: "Стены: срез, прозрачные, без стен" } },
};

export const Estimate: StoryObj<typeof EstimateShot> = {
  render: (args) => <EstimateShot {...args} />,
  args: { ...CONTENT.estimate, lines: estimateLines(), width: 820 },
  argTypes: {
    lines: { control: "object", description: "Строки: раздел, название, ед., количество, цена" },
    sections: { control: "check", options: estimateSections() },
    title: { control: "text" },
  },
};
