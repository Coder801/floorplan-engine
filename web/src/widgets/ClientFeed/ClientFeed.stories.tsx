// The client's chat with the assistant in the questions panel of the database viewer (the panel
// body scrolls; 360 px — a phone, Wide — the desktop panel, 420 px): Client — a short conversation
// in progress (an answer in the drawing, one with the studio, the current question with its
// chips); Greeting — the whole history behind "Показать раньше", the greeting with "Начать" /
// "Позже"; Forward — a proposed question for the studio with «Отправить» / «Не надо»; Answered — the assistant's own answer about objects with «Показать на чертеже»; the setup chat of the first visit at the start of the history; a general message to the studio and its reply; all answered, read only, empty, a server
// error; dark, English and Ukrainian. AskAssistant — opened by "Спросить ассистента" in the pinned
// hint: the question being asked steps aside, the chip names the object, the input has the focus. The API is a fake in memory (mock.ts): a reply is added and
// the assistant asks the next question, nothing is sent
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useRef, useState } from "react";
import type { QuestionsMemory } from "@/shared/questions";
import type { Project } from "@/shared/types";
import { ClientFeed } from ".";
import {
  CLIENT_GENERAL, CLIENT_NOTES, CLIENT_THREADS, SETUP_TALK, answeredThread, chatThread, clientThreadsApi, forwardThread, requestThread, thinkingThread,
} from "./mock";

const base: Project = {
  id: "kv42", name: "kv42", title: "Квартира", built: 1, stale: false, stages: [], open_questions: 2, preview: false,
  can: { choose_variant: true, answer: true, review: false, note: true }, report: { questions: [], issues: [] }, answers: {},
  artifact: true, dxf: null, files: [], sources: [], model: [], work: true,
};

type Args = Parameters<typeof ClientFeed>[0];

function Live(args: Args) {
  const memory = useRef<QuestionsMemory>({ ...args.memory.current });
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  return <ClientFeed {...args} memory={memory} drafts={drafts} onDraft={(k, text) => setDrafts((all) => ({ ...all, [k]: text }))} />;
}

const meta = {
  title: "Widgets/ClientFeed",
  component: ClientFeed,
  args: {
    project: base, notes: CLIENT_NOTES, titleOf: () => "Розетка у кровати", stages: ["plan", "electrical"],
    onShowQuestion: () => {}, onShowNote: () => {}, drafts: {}, onDraft: () => {},
    memory: { current: { drafts: {} } }, onUnavailable: () => {}, onSettled: () => {}, api: clientThreadsApi(),
  } as Args,
  render: (args) => <Live {...args} />,
  decorators: [(Story, c) => (
    <div style={{ width: (c.parameters.width as number | undefined) ?? 360, height: 640, overflow: "auto", padding: 12, background: "var(--panel)" }}>
      <Story />
    </div>
  )],
} satisfies Meta<typeof ClientFeed>;

export default meta;
type Story = StoryObj<typeof meta>;

// A short conversation: what was answered, and the question being asked now
const SHORT = CLIENT_THREADS.filter((d) => ["c1", "c4", "c5", "c6"].includes(d.id));
const started = { memory: { current: { drafts: {}, dialog: { started: "yes" as const } } } };

export const Client: Story = { args: { api: clientThreadsApi(SHORT), notes: [], ...started } };
export const Wide: Story = { args: { api: clientThreadsApi(SHORT), notes: [], ...started }, parameters: { width: 420 } };
export const Greeting: Story = {};
// A message to the studio without a question and its reply; nothing to answer, the field writes to the studio
export const General: Story = { args: { api: clientThreadsApi([...CLIENT_THREADS.filter((d) => !d.waiting_for_you), ...CLIENT_GENERAL]) } };
// The chat assistant understood a message and asks «Верно?»; still answering
export const Understood: Story = { args: { api: clientThreadsApi([CLIENT_THREADS[0], requestThread()]), notes: [] } };
// The chat assistant answered a question about the drawing: «Показать на чертеже» under the answer
// (the objects of meta.refs on the page — here all; the first opens on its sheet, the rest join it)
export const Answered: Story = {
  args: { api: clientThreadsApi([CLIENT_THREADS[0], answeredThread()]), notes: [], present: () => true,
          stageOf: (k: string) => (k.startsWith("point:") ? "electrical" : "wiring") },
};
export const AnsweredDark: Story = { ...Answered, globals: { theme: "dark" } };
// The assistant talks and proposes a question only the studio decides: «Отправить» / «Не надо»,
// «изменить текст»; an older open proposal above without buttons. Sent — the mark; personal — the specialist
export const Forward: Story = { args: { api: clientThreadsApi([forwardThread({ earlier: true })]), notes: [] } };
export const ForwardDark: Story = { ...Forward, globals: { theme: "dark" } };
export const ForwardSent: Story = { args: { api: clientThreadsApi([forwardThread({ status: "sent" })]), notes: [] } };
export const ForwardPersonal: Story = { args: { project: { ...base, side: "client", personal: true }, api: clientThreadsApi([forwardThread()]), notes: [] } };
// A plain conversational reply: an ordinary bubble
export const Chat: Story = { args: { api: clientThreadsApi([chatThread()]), notes: [] } };
export const Thinking: Story = { args: { api: clientThreadsApi([CLIENT_THREADS[0], thinkingThread()]), notes: [] } };
export const AllAnswered: Story = { args: { api: clientThreadsApi(CLIENT_THREADS.filter((d) => !d.waiting_for_you)) } };
export const ReadOnly: Story = { args: { project: { ...base, can: { choose_variant: false, answer: false, review: false } } } };
// The setup chat of the first visit opens the history (read only), then the questions; and in the dark
export const SetupTalk: Story = { args: { project: { ...base, side: "client", setup_talk: SETUP_TALK }, api: clientThreadsApi(SHORT), notes: [] } };
export const SetupTalkDark: Story = { ...SetupTalk, globals: { theme: "dark" } };
// "Мой ремонт": the specialist instead of the studio
export const Personal: Story = { args: { project: { ...base, side: "client", personal: true } } };
export const Empty: Story = { args: { api: clientThreadsApi([]), notes: [] } };
export const ServerError: Story = {
  args: { api: { ...clientThreadsApi(), list: async () => { throw new Error("500: Internal Server Error"); } } },
};
export const Dark: Story = { args: { api: clientThreadsApi(SHORT), notes: [], ...started }, globals: { theme: "dark" } };
export const DarkWide: Story = { args: { api: clientThreadsApi(SHORT), notes: [], ...started }, globals: { theme: "dark" }, parameters: { width: 420 } };
export const English: Story = { args: { api: clientThreadsApi(SHORT), notes: [], ...started }, globals: { lang: "en" } };
export const Ukrainian: Story = { args: { api: clientThreadsApi(SHORT), notes: [], ...started }, globals: { lang: "uk" } };

// "Спросить ассистента" in the pinned hint (widgets/Tip): the assistant is on at the server
const withAssistant = () => {
  const api = clientThreadsApi(SHORT);
  return { ...api, list: async (key: string, kind?: "question" | "general") => ({ ...(await api.list(key, kind)), assistant: { on: true } }) };
};
export const AskAssistant: Story = { args: { api: withAssistant(), notes: [], ask: { key: "point:bed_s1", n: 1 }, ...started } };
export const AskAssistantDark: Story = { ...AskAssistant, globals: { theme: "dark" } };
