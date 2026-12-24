import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { stubApi } from "@/shared/testApi";
import type { ChatMessage, ChatThread } from "@/shared/types";
import { ProjectChat } from "./chat";

const at = "2026-12-24T10:00:00+00:00";
const msg = (m: Partial<ChatMessage>): ChatMessage => ({
  id: "m", author: "user", label: "Иван", role: "client", text: "", created: at, hidden: false, kind: "message", ...m,
});
const THREAD: ChatThread = {
  id: "t1", audience: "client", state: "open", created: at,
  messages: [
    msg({ id: "m1", text: "Когда начнёте?", hidden: true }),
    msg({ id: "m2", author: "analyzer", label: "", role: "", text: "Это решает студия.", hidden: true,
          kind: "offer", status: "sent", offer: "Когда начало работ?" }),
    msg({ id: "m3", text: "Когда начало работ?", kind: "forwarded" }),
  ],
};

describe("ProjectChat", () => {
  it("loads on request and marks what the studio does not see", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ "GET /api/admin/projects/p1/chat": [THREAD] });
    render(<ProjectChat id="p1" />);
    expect(sent).toHaveLength(0);  // not fetched with the project page
    await user.click(screen.getByRole("button", { name: "Показать" }));
    expect(await screen.findByText("Когда начнёте?")).toBeInTheDocument();
    expect(screen.getAllByText("скрыто от студии")).toHaveLength(2);
    expect(screen.getByText("предложил отправить: отправлено")).toBeInTheDocument();
    expect(screen.getByText("вопрос студии")).toBeInTheDocument();
    expect(screen.getByText("Вопрос: «Когда начало работ?»")).toBeInTheDocument();
    expect(screen.getByText("Ассистент")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Обновить" })).toBeInTheDocument();
  });

  it("says when there are no messages", async () => {
    const user = userEvent.setup();
    stubApi({ "GET /api/admin/projects/p1/chat": [] });
    render(<ProjectChat id="p1" />);
    await user.click(screen.getByRole("button", { name: "Показать" }));
    expect(await screen.findByText("Сообщений нет")).toBeInTheDocument();
  });
});
