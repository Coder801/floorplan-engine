import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { view } from "@/shared/store";
import { fail, stubApi } from "@/shared/testApi";
import { note } from "@/shared/testData";
import { useNotes } from "./useNotes";

afterEach(() => { vi.useRealTimers(); });

describe("useNotes", () => {
  it("reads the notes into the shared state for the pins; a check that ended reads the project", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let state: "checking" | "applied" = "checking";
    stubApi({ "GET /api/projects/p1/threads?kind=note": () => ({ threads: [note({ state })], waiting_for_you: 0 }) });
    const onSettled = vi.fn();
    const { result } = renderHook(() => useNotes("p1", true, onSettled));
    await waitFor(() => expect(result.current.list?.notes).toHaveLength(1));
    expect(view.get().notes.map((n) => n.state)).toEqual(["checking"]);
    state = "applied";
    await act(async () => { await vi.advanceTimersByTimeAsync(3100); });
    expect(view.get().notes.map((n) => n.state)).toEqual(["applied"]);
    expect(onSettled).toHaveBeenCalledOnce();
  });

  it("a server without notes (404): unavailable, no pins", async () => {
    stubApi({ "GET /api/projects/p1/threads?kind=note": fail(404, "нет тредов") });
    const { result } = renderHook(() => useNotes("p1", true, () => {}));
    await waitFor(() => expect(result.current.unavailable).toBe(true));
    expect(view.get().notes).toEqual([]);
  });

  it("off (the folder viewer) — asks nothing", () => {
    const sent = stubApi({});
    renderHook(() => useNotes("p1", false, () => {}));
    expect(sent).toEqual([]);
  });
});
