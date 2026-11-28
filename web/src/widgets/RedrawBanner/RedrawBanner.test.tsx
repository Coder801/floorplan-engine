import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RedrawStatus } from "@/shared/notes";
import { fail, stubApi } from "@/shared/testApi";
import { RedrawBanner } from "./index";

const status = (over: Partial<RedrawStatus> = {}): RedrawStatus => ({ state: "queued", version: 14, build: null, error: null, applied: 1, ...over });
const R = "/api/projects/p1/notes/redraw";

afterEach(() => { vi.useRealTimers(); });

describe("RedrawBanner", () => {
  it("nothing when no edit waits", () => {
    const { container } = render(<RedrawBanner projectKey="p1" applied={0} onDone={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("the studio redraws: the build modal until the redraw of its version is built, then the sheets are read again", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    // an older build answers first (a restarted server), then the running one, then built
    let answer = status({ state: "built", version: 13 });
    const sent = stubApi({ [`POST ${R}`]: status(), [`GET ${R}`]: () => answer });
    const onDone = vi.fn();
    render(<RedrawBanner projectKey="p1" applied={1} onDone={onDone} pollMs={100} />);
    expect(screen.getByText("Правок ждут перерисовки: 1")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Перерисовать чертёж" }));
    expect(sent[0]).toMatchObject({ method: "POST", path: R });
    expect(screen.getByRole("alertdialog")).toHaveTextContent("Перерисовываю чертёж…");
    await act(async () => { await vi.advanceTimersByTimeAsync(150); });
    answer = status({ state: "running" });
    await act(async () => { await vi.advanceTimersByTimeAsync(150); });
    expect(onDone).not.toHaveBeenCalled();
    answer = status({ state: "built", build: "b1" });
    await act(async () => { await vi.advanceTimersByTimeAsync(150); });
    expect(onDone).toHaveBeenCalledOnce();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("a build that did not come out: the server's error in the band", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    stubApi({ [`POST ${R}`]: status(), [`GET ${R}`]: status({ state: "failed", error: "трасса не найдена" }) });
    const onFailed = vi.fn();
    render(<RedrawBanner projectKey="p1" applied={1} onDone={() => {}} onFailed={onFailed} pollMs={100} />);
    await user.click(screen.getByRole("button", { name: "Перерисовать чертёж" }));
    await act(async () => { await vi.advanceTimersByTimeAsync(150); });
    expect(screen.getByRole("alert")).toHaveTextContent("трасса не найдена");
    expect(onFailed).toHaveBeenCalledOnce();
  });

  it("a refusal (409) — its text, no modal", async () => {
    const user = userEvent.setup();
    stubApi({ [`POST ${R}`]: fail(409, "чертёж уже перерисовывается") });
    render(<RedrawBanner projectKey="p1" applied={2} onDone={() => {}} />);
    await user.click(screen.getByRole("button", { name: "Перерисовать чертёж" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("чертёж уже перерисовывается");
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });
});
