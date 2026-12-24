// The question for the studio the chat assistant proposes, under its bubble (320 px, as in the chat):
// open with «Отправить» / «Не надо» / «изменить текст», an older one without buttons, busy, sent,
// "Мой ремонт" (the specialist); dark and English. Clicks do nothing
import type { Meta, StoryObj } from "@storybook/react-vite";
import { ForwardCard } from ".";

const meta = {
  title: "Widgets/ForwardCard",
  component: ForwardCard,
  args: { text: "Когда бригада сможет начать электромонтаж?", state: "open", live: true, onSend: () => {}, onDismiss: () => {} },
  decorators: [(Story) => <div style={{ width: 320, padding: 12, background: "var(--panel)" }}><Story /></div>],
} satisfies Meta<typeof ForwardCard>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Open: Story = {};
export const Older: Story = { args: { live: false } };
export const Busy: Story = { args: { busy: true } };
export const Sent: Story = { args: { state: "sent", live: false } };
export const Personal: Story = { args: { personal: true } };
export const Dark: Story = { globals: { theme: "dark" } };
export const English: Story = { args: { text: "When can the crew start the wiring?" }, globals: { lang: "en" } };
