import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { revision, revisionList } from "@/shared/testData";
import { RevisionMenu } from "./index";

const two = revisionList({
  revisions: [revision(), revision({ number: 2, name: "v2", label: "Правки заказчика 28.11", version: 9, author: { kind: "user", name: "Анна" } })],
});

describe("RevisionMenu", () => {
  it("the current state first, then the revisions newest first; a pick goes up", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    render(<RevisionMenu list={two} shown={null} onPick={onPick} />);
    await user.click(screen.getByRole("button", { name: "Редакция: Текущая" }));
    const items = screen.getAllByRole("menuitemradio");
    expect(items.map((i) => i.textContent)).toEqual([
      expect.stringMatching(/^Текущая/), expect.stringMatching(/^v2Правки заказчика 28\.11/), expect.stringMatching(/^v1После генерации/),
    ]);
    expect(items[0]).toHaveAttribute("aria-checked", "true");
    await user.click(items[2]);
    expect(onPick).toHaveBeenCalledWith(1);
  });

  it("a fixed current state is its revision: picking it is the live page", async () => {
    const user = userEvent.setup();
    const onPick = vi.fn();
    const fixed = revisionList({ revisions: [revision(), revision({ number: 2, name: "v2", current: true })], fixed: true });
    render(<RevisionMenu list={fixed} shown={1} onPick={onPick} />);
    await user.click(screen.getByRole("button", { name: "Редакция: v1" }));
    expect(screen.queryByRole("menuitemradio", { name: /Текущая/ })).toBeNull();
    expect(screen.getByRole("menuitemradio", { name: /v1/ })).toHaveAttribute("aria-checked", "true");
    await user.click(screen.getByRole("menuitemradio", { name: /v2/ }));
    expect(onPick).toHaveBeenCalledWith(null);
    expect(screen.queryByRole("button", { name: "Зафиксировать редакцию" })).toBeNull();
  });

  it("the engineering mode says who fixed it and the model version; no build is said", async () => {
    const user = userEvent.setup();
    const list = revisionList({ revisions: [revision({ built: false, artifact: false }), two.revisions[1]] });
    render(<RevisionMenu list={list} shown={null} onPick={vi.fn()} details />);
    await user.click(screen.getByRole("button", { name: /Редакция/ }));
    expect(screen.getByRole("menuitemradio", { name: /v2/ })).toHaveTextContent(/Анна · версия модели 9/);
    expect(screen.getByRole("menuitemradio", { name: /v1/ })).toHaveTextContent(/автоматически/);
    expect(screen.getByRole("menuitemradio", { name: /v1/ })).toHaveTextContent(/нет сборки/);
  });

  it("the studio fixes the current state with a label; a refusal stays in the form", async () => {
    const user = userEvent.setup();
    const onFix = vi.fn().mockRejectedValueOnce(new Error("409: уже зафиксирована")).mockResolvedValueOnce(undefined);
    render(<RevisionMenu list={two} shown={null} onPick={vi.fn()} onFix={onFix} />);
    await user.click(screen.getByRole("button", { name: /Редакция/ }));
    await user.click(screen.getByRole("button", { name: "Зафиксировать редакцию" }));
    await user.type(screen.getByRole("textbox", { name: "Подпись (необязательно)" }), "Правки 29.11");
    await user.click(screen.getByRole("button", { name: "Зафиксировать" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не получилось: 409: уже зафиксирована");
    expect(onFix).toHaveBeenLastCalledWith("Правки 29.11");
    await user.click(screen.getByRole("button", { name: "Зафиксировать" }));
    await waitFor(() => expect(screen.queryByRole("textbox")).toBeNull());
    expect(onFix).toHaveBeenCalledTimes(2);
  });

  it("without the right there is no fix button", async () => {
    const user = userEvent.setup();
    render(<RevisionMenu list={{ ...two, can_fix: false }} shown={null} onPick={vi.fn()} onFix={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: /Редакция/ }));
    expect(screen.queryByRole("button", { name: "Зафиксировать редакцию" })).toBeNull();
  });
});
