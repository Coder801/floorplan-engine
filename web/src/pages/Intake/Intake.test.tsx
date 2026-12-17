import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { summary } from "@/shared/testData";
import type { IntakeStatus } from "@/shared/types";
import { Intake } from "./index";

const waiting = (intake_status: IntakeStatus, over = {}) =>
  summary({ id: "p1", title: "Квартира", intake_status, intake_since: "2026-12-05T10:30:00Z", ...over });
const props = { contact: { email: "ira@example.com" }, onCreated: vi.fn(), onChanged: vi.fn() };

afterEach(() => { vi.useRealTimers(); });

describe("Intake: the screen by status", () => {
  it("upload: the form for a new project", () => {
    render(<Intake {...props} screen="upload" project={null} />);
    expect(screen.getByRole("heading", { level: 1, name: "Загрузите дизайн-проект" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Название проекта" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Отправить" })).toBeDisabled();
  });

  it("queued: received, the promise with the e-mail", () => {
    render(<Intake {...props} screen="queued" project={waiting("queued")} />);
    expect(screen.getByRole("heading", { level: 1, name: "Проект принят" })).toBeInTheDocument();
    expect(screen.getByText("Разберём в течение одного рабочего дня и пришлём письмо на ira@example.com.")).toBeInTheDocument();
    expect(screen.getByText("Квартира")).toBeInTheDocument();
    expect(screen.getByText(/^Отправлен 5 декабря/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Отправить/ })).not.toBeInTheDocument();
  });

  it("in_progress: the same promise; a phone login is answered in Telegram", () => {
    render(<Intake {...props} contact={{ email: null, phone: "+380501234567" }} screen="in_progress" project={waiting("in_progress")} />);
    expect(screen.getByRole("heading", { level: 1, name: "Разбираем ваш проект" })).toBeInTheDocument();
    expect(screen.getByText("Разберём в течение одного рабочего дня и напишем вам в Telegram.")).toBeInTheDocument();
  });

  it("needs_input: the operator's reason and the form for more files, without a name", () => {
    render(<Intake {...props} screen="needs_input" project={waiting("needs_input", { intake_reason: "Пришлите чертёж в PDF" })} />);
    expect(screen.getByRole("heading", { level: 1, name: "Нужны ещё файлы" })).toBeInTheDocument();
    expect(screen.getByText("Пришлите чертёж в PDF")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: /Я загружаю дизайн-проект/ })).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Отправить файлы" })).toBeDisabled();
  });

  it("needs_input without a reason says what is usually missing", () => {
    render(<Intake {...props} screen="needs_input" project={waiting("needs_input", { intake_reason: null })} />);
    expect(screen.getByText(/Пришлите чертёж в PDF/)).toBeInTheDocument();
  });
});

describe("Intake: the card is polled while the project waits", () => {
  it("asks every minute; the same status changes nothing, a new one is passed on", async () => {
    vi.useFakeTimers();
    const onChanged = vi.fn();
    const load = vi.fn()
      .mockResolvedValueOnce(waiting("queued"))
      .mockResolvedValueOnce(waiting("ready"));
    render(<Intake {...props} onChanged={onChanged} load={load} screen="queued" project={waiting("queued")} />);
    expect(load).not.toHaveBeenCalled();
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    expect(load).toHaveBeenCalledWith("p1");
    expect(onChanged).not.toHaveBeenCalled();
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
    expect(onChanged).toHaveBeenCalledWith(expect.objectContaining({ intake_status: "ready" }));
  });

  it("does not ask from a hidden tab", async () => {
    vi.useFakeTimers();
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    const load = vi.fn().mockResolvedValue(waiting("ready"));
    render(<Intake {...props} load={load} screen="in_progress" project={waiting("in_progress")} />);
    await act(async () => { await vi.advanceTimersByTimeAsync(120_000); });
    expect(load).not.toHaveBeenCalled();
    hidden.mockRestore();
  });

  it("the upload screen asks nothing", async () => {
    vi.useFakeTimers();
    const load = vi.fn();
    render(<Intake {...props} load={load} screen="upload" project={null} />);
    await act(async () => { await vi.advanceTimersByTimeAsync(120_000); });
    expect(load).not.toHaveBeenCalled();
  });
});
