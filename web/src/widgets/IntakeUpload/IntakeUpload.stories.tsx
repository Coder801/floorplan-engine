// "Мой ремонт" upload without the API: an empty form, a filled one, uploading (the story presses
// "Send" itself, the fake stops at 42 %), a refusal with the server's detail, more files for a
// waiting project, the dark theme
import type { Meta, StoryObj } from "@storybook/react-vite";
import { summary } from "@/shared/testData";
import { UploadAborted, UploadError } from "@/shared/upload";
import { IntakeUpload, type IntakeSend } from ".";

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const file = (name: string, mb: number, type: string) => {
  const f = new File(["x"], name, { type });
  Object.defineProperty(f, "size", { value: mb * 1024 * 1024 });
  return f;
};
const files = [
  file("Дизайн-проект_квартира.pdf", 48.6, "application/pdf"),
  file("Обмерный план.pdf", 2.1, "application/pdf"),
  file("Кухня, стена с размерами.jpg", 3.4, "image/jpeg"),
];
const filled = { name: "Квартира", files, consent: true };

const done: IntakeSend = async (_b, { onProgress }) => {
  for (const p of [0.2, 0.5, 0.8, 1]) { await wait(300); onProgress?.(p); }
  await wait(500);
  return summary({ intake_status: "queued" });
};
const stuck: IntakeSend = (_b, { onProgress, signal }) => new Promise((_r, reject) => {
  onProgress?.(0.42);
  signal?.addEventListener("abort", () => reject(new UploadAborted()));
});
const refused: IntakeSend = async () => { await wait(300); throw new UploadError(413, "Дизайн-проект_квартира.pdf: файл больше 100 МБ"); };
const press = async ({ canvasElement }: { canvasElement: HTMLElement }) => {
  canvasElement.querySelector<HTMLButtonElement>("button[type=submit]")?.click();
  await wait(400);
};

const meta = {
  title: "Widgets/IntakeUpload",
  component: IntakeUpload,
  args: { onDone: () => {}, send: done },
  parameters: { layout: "padded" },
  render: (args) => <div style={{ maxWidth: 560 }}><IntakeUpload {...args} /></div>,
} satisfies Meta<typeof IntakeUpload>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Empty: Story = {};
export const Files: Story = { args: { initial: filled } };
export const Uploading: Story = { args: { initial: filled, send: stuck }, play: press };
export const ServerError: Story = { args: { initial: filled, send: refused }, play: press };
export const MoreFiles: Story = { args: { project: "p1", initial: { files: files.slice(0, 1) } } };
export const Dark: Story = { args: { initial: filled }, globals: { theme: "dark" } };
export const English: Story = { args: { initial: { ...filled, name: "Flat" } }, globals: { lang: "en" } };
