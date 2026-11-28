// The studio's band when accepted notes wait for the redraw: the button starts the build (the
// modal stays about 3 s, then the fake status says built), a refusal (409); dark and English
import type { Meta, StoryObj } from "@storybook/react-vite";
import type { RedrawStatus } from "@/shared/notes";
import { note } from "@/shared/testData";
import { RedrawBanner } from ".";

const status = (state: RedrawStatus["state"]): RedrawStatus => ({ state, version: 14, build: null, error: null, applied: 3 });
let asked = 0;

const meta = {
  title: "Widgets/RedrawBanner",
  component: RedrawBanner,
  args: {
    projectKey: "kv42", applied: 3, onDone: () => {}, pollMs: 1000,
    api: {
      create: async () => note(),
      list: async () => ({ notes: [], waiting_for_you: 0 }),
      redraw: async () => { asked = 0; return status("queued"); },
      redrawStatus: async () => status(++asked > 3 ? "built" : "running"),
    },
  },
} satisfies Meta<typeof RedrawBanner>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Default: Story = {};
export const Refused: Story = {
  args: { api: { ...meta.args.api, redraw: async () => { throw new Error("дождитесь проверки заметок: ИИ ещё правит модель"); } } },
};
export const Dark: Story = { globals: { theme: "dark" } };
export const English: Story = { globals: { lang: "en" } };
