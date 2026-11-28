import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { RevisionBanner } from "./index";

describe("RevisionBanner", () => {
  it("says the revision is read only and goes back to the current one", async () => {
    const user = userEvent.setup();
    const onCurrent = vi.fn();
    render(<RevisionBanner name="v1" onCurrent={onCurrent} />);
    expect(screen.getByRole("status")).toHaveTextContent("Вы смотрите редакцию v1 — только просмотр.");
    expect(screen.queryByRole("button", { name: "Пересобрать" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "К текущей" }));
    expect(onCurrent).toHaveBeenCalledOnce();
  });

  it("a revision without a build: the studio rebuilds it, a refusal is shown", async () => {
    const user = userEvent.setup();
    const onBuild = vi.fn().mockRejectedValueOnce(new Error("422: сборка без листов")).mockResolvedValueOnce(undefined);
    render(<RevisionBanner name="v1" onCurrent={vi.fn()} onBuild={onBuild} />);
    await user.click(screen.getByRole("button", { name: "Пересобрать" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не получилось: 422: сборка без листов");
    await user.click(screen.getByRole("button", { name: "Пересобрать" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(onBuild).toHaveBeenCalledTimes(2);
  });
});
