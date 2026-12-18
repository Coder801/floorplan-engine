import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ResetSetup } from ".";

const submit = () => userEvent.click(screen.getByRole("button", { name: "Сбросить и пересчитать" }));

describe("ResetSetup", () => {
  it("resets only after the confirmation, then closes; cancel changes nothing", async () => {
    const onReset = vi.fn(async () => true), onClose = vi.fn();
    render(<ResetSetup onReset={onReset} onClose={onClose} />);
    expect(screen.getByRole("alertdialog", { name: "Сбросить настройки проекта?" })).toBeInTheDocument();
    expect(screen.getByText(/откроется чат с вопросами/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Отмена" }));
    expect(onReset).not.toHaveBeenCalled();
    await submit();
    expect(onReset).toHaveBeenCalledOnce();
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("says when there was nothing to reset", async () => {
    const onClose = vi.fn();
    render(<ResetSetup onReset={async () => false} onClose={onClose} />);
    await submit();
    expect(await screen.findByRole("status")).toHaveTextContent("Сбрасывать нечего");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("a refusal stays in the dialog and can be tried again", async () => {
    const onClose = vi.fn();
    render(<ResetSetup onReset={async () => { throw new Error("не хватает ввода"); }} onClose={onClose} />);
    await submit();
    expect(await screen.findByRole("alert")).toHaveTextContent("не хватает ввода");
    expect(screen.getByRole("button", { name: "Сбросить и пересчитать" })).toBeEnabled();
    expect(onClose).not.toHaveBeenCalled();
  });
});
