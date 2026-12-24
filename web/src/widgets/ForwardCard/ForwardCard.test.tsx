import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ForwardCard } from "./index";

const Q = "Когда бригада сможет начать?";

describe("ForwardCard", () => {
  it("open: the question in quotes, «Отправить» sends the proposed words (no text), «Не надо» dismisses", async () => {
    const onSend = vi.fn();
    const onDismiss = vi.fn();
    const user = userEvent.setup();
    render(<ForwardCard text={Q} state="open" live onSend={onSend} onDismiss={onDismiss} />);
    expect(screen.getByRole("group", { name: "Отправить ли вопрос студии" })).toBeInTheDocument();
    expect(screen.getByText("Отправить студии вопрос:")).toBeInTheDocument();
    expect(screen.getByText(`„${Q}“`)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    expect(onSend).toHaveBeenCalledWith(undefined);
    await user.click(screen.getByRole("button", { name: "Не надо" }));
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("«изменить текст»: the quote becomes a field, «Отправить» sends the edited words; empty — cannot send", async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    render(<ForwardCard text={Q} state="open" live onSend={onSend} onDismiss={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: "изменить текст" }));
    const field = screen.getByRole("textbox", { name: "Вопрос студии" });
    expect(field).toHaveValue(Q);
    expect(screen.queryByRole("button", { name: "изменить текст" })).toBeNull();
    await user.clear(field);
    expect(screen.getByRole("button", { name: "Отправить" })).toBeDisabled();
    await user.type(field, "Когда начнёте и сколько дней?");
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    expect(onSend).toHaveBeenCalledWith("Когда начнёте и сколько дней?");
  });

  it("edited back to the same words — sent as proposed", async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    render(<ForwardCard text={Q} state="open" live onSend={onSend} onDismiss={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: "изменить текст" }));
    await user.click(screen.getByRole("button", { name: "Отправить" }));
    expect(onSend).toHaveBeenCalledWith(undefined);
  });

  it("busy: the buttons wait", () => {
    render(<ForwardCard text={Q} state="open" live busy onSend={vi.fn()} onDismiss={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Отправить" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Не надо" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "изменить текст" })).toBeDisabled();
  });

  it("an older open proposal, or no right to write: the words without buttons", () => {
    const { unmount } = render(<ForwardCard text={Q} state="open" live={false} onSend={vi.fn()} onDismiss={vi.fn()} />);
    expect(screen.getByText(`„${Q}“`)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
    unmount();
    render(<ForwardCard text={Q} state="open" live />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("sent — one mark; dismissed — nothing", () => {
    const { container, unmount } = render(<ForwardCard text={Q} state="sent" live={false} />);
    expect(container).toHaveTextContent(/^Отправлено студии$/);
    unmount();
    const gone = render(<ForwardCard text={Q} state="dismissed" live={false} />);
    expect(gone.container).toBeEmptyDOMElement();
  });

  it("«Мой ремонт»: the specialist, never the studio", () => {
    const { container, unmount } = render(<ForwardCard text={Q} state="open" live personal onSend={vi.fn()} onDismiss={vi.fn()} />);
    expect(screen.getByText("Отправить специалисту вопрос:")).toBeInTheDocument();
    expect(container).not.toHaveTextContent(/студи/i);
    unmount();
    render(<ForwardCard text={Q} state="sent" live={false} personal />);
    expect(screen.getByText("Отправлено специалисту")).toBeInTheDocument();
  });
});
