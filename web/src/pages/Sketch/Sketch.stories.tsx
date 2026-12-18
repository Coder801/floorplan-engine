// The first visit of a client, without the API: the sketch of a small synthetic flat and the chat
// with the steps of the wizard; a phone, "Мой ремонт", the project still loading, dark, English.
// "Build the project" is refused, so the way out of a refusal is seen too
import type { Meta, StoryObj } from "@storybook/react-vite";
import { buildDrawing } from "@/engine/sheet/drawing";
import { item, page, project, question, reserve, variants } from "@/shared/testData";
import { setupOf } from "@/widgets/Wizard/steps";
import { Sketch } from ".";

const electrical = page({
  name: "Электрика", stage: "electrical",
  items: [
    item("A-WALL", { d: "M40 40H380V250H40ZM200 40V250", w: 2 }),
    item("E-SOCKET", { o: "point:s1", d: "M60 44h8v8h-8z" }), item("E-SOCKET", { o: "point:s2", d: "M360 200h8v8h-8z" }),
    item("E-LIGHT", { o: "point:l1", d: "M116 140h8v8h-8z" }), item("E-LIGHT", { o: "point:l2", d: "M286 140h8v8h-8z" }),
  ],
});
const flat = project({
  title: "Квартира на Садовой", work: true, can: { choose_variant: true, answer: true, review: false, note: true },
  report: { questions: [
    question({ id: "panel_phases", stage: "panel", answer: "choice", assumption: 1, unit: undefined }),
    question({ id: "panel_input", stage: "panel", answer: "value", assumption: 63, unit: "A", text: "Расчётный ток 40 А, ближайший номинал 50 А." }),
    question({ id: "panel_backup", stage: "panel", answer: "choice", assumption: "plug", unit: undefined }),
    question({ id: "panel_reserve", stage: "panel", answer: "groups", assumption: null, unit: undefined }),
  ], issues: [] },
});

const meta = {
  title: "Pages/Sketch",
  component: Sketch,
  parameters: { layout: "fullscreen" },
  beforeEach: () => { localStorage.removeItem(`sketch:${flat.id}`); },
  args: {
    project: flat, setup: setupOf(flat, variants(), 2700, reserve()), page: electrical, drawing: buildDrawing([electrical]),
    onBuild: async () => { throw new Error("сервер не отвечает"); }, onAsIs: () => {}, api: { general: async () => ({}) as never },
  },
} satisfies Meta<typeof Sketch>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Client: Story = {};
export const Personal: Story = { args: { project: { ...flat, personal: true } } };
export const Panel: Story = { args: { setup: setupOf(flat, null, null, reserve()) } };
export const Loading: Story = { args: { setup: null, page: null, drawing: null } };
export const Dark: Story = { globals: { theme: "dark" } };
export const English: Story = { globals: { lang: "en" } };
