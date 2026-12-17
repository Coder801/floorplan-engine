// "Мой ремонт" before the viewer, without the API: the upload screen, waiting in the queue (e-mail
// and, after a phone login, Telegram), being parsed, more files asked for; the dark and blueprint
// themes. The poll answers the same card, so the screen stays as it is
import type { Meta, StoryObj } from "@storybook/react-vite";
import { summary } from "@/shared/testData";
import type { IntakeStatus } from "@/shared/types";
import { Intake } from ".";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const card = (intake_status: IntakeStatus, over = {}) =>
  summary({ id: "p1", title: "Квартира на Садовой", intake_status, intake_since: "2026-12-05T10:30:00Z", built: null, ...over });

const meta = {
  title: "Pages/Intake",
  component: Intake,
  args: {
    screen: "queued",
    project: card("queued"),
    contact: { email: "ira@example.com" },
    onCreated: () => {},
    onChanged: () => {},
    load: async () => card("queued"),
    send: async (_b, { onProgress }) => {
      for (const p of [0.3, 0.7, 1]) { await wait(300); onProgress?.(p); }
      return card("queued");
    },
  },
} satisfies Meta<typeof Intake>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Upload: Story = { args: { screen: "upload", project: null } };
export const Queued: Story = {};
export const QueuedTelegram: Story = { args: { contact: { email: null, phone: "+380501234567" } } };
export const InProgress: Story = { args: { screen: "in_progress", project: card("in_progress"), load: async () => card("in_progress") } };
export const NeedsInput: Story = {
  args: {
    screen: "needs_input",
    project: card("needs_input", { intake_reason: "На фото нет размеров стен. Пришлите обмерный план или чертёж в PDF." }),
    load: async () => card("needs_input"),
  },
};
export const Dark: Story = { ...NeedsInput, globals: { theme: "dark" } };
export const DarkUpload: Story = { ...Upload, globals: { theme: "dark" } };
export const Blueprint: Story = { globals: { theme: "blueprint" } };
export const English: Story = { globals: { lang: "en" } };
