import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { resetSelection, view } from "@/shared/store";
import { useWalls } from "./useWalls";

// Sheets: 0 — electrical, 1 — elevations of the electrics; the wall page itself is not needed here
function setup() {
  const state = { sheet: 0 as number | null, wallKey: null as string | null };
  const openSheet = vi.fn((i: number) => { state.sheet = i; return true; });
  const hook = renderHook(() => useWalls({
    walls: [], wall: null, wallKey: state.wallKey, setWallKey: (k) => { state.wallKey = k; },
    sheet: state.sheet, setSheet: (i) => { state.sheet = i; }, elevSheets: [1], sheetStage: state.sheet === 0 ? "electrical" : "elevations",
    services: undefined, onWalls: state.sheet === 1, openSheet, pointWallSheet: 1,
  }));
  return { state, openSheet, hook };
}

beforeEach(() => resetSelection());

describe("useWalls: from a hint to the wall and back", () => {
  it("\"Back\" opens the sheet of the hint again, right at its point", () => {
    const { state, openSheet, hook } = setup();
    expect(hook.result.current.backFromWall).toBeUndefined();
    view.set({ pinned: "point:s1" });
    act(() => hook.result.current.toWall!("elevation:k.w1"));
    hook.rerender();
    expect(state).toEqual({ sheet: 1, wallKey: "elevation:k.w1" });
    act(() => hook.result.current.backFromWall!());
    expect(openSheet).toHaveBeenLastCalledWith(0);
    expect(view.get().goto).toEqual({ key: "point:s1", stage: "electrical" });
    hook.rerender();
    expect(hook.result.current.backFromWall).toBeUndefined();
  });

  it("another tab off the elevations forgets the way back", () => {
    const { state, hook } = setup();
    act(() => hook.result.current.toWall!("elevation:k.w1"));
    hook.rerender();
    expect(hook.result.current.backFromWall).toBeDefined();
    state.sheet = 2;
    hook.rerender();
    expect(hook.result.current.backFromWall).toBeUndefined();
  });
});
