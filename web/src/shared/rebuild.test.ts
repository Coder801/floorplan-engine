import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { watchBuilding, watchRebuild } from "./rebuild";

describe("watchRebuild", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("document", { hidden: false, addEventListener: vi.fn(), removeEventListener: vi.fn() });
    vi.stubGlobal("window", { addEventListener: vi.fn(), removeEventListener: vi.fn() });
  });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("время сборки изменилось — один раз зовёт onRebuilt", async () => {
    let built = 1;
    const onRebuilt = vi.fn();
    const stop = watchRebuild(async () => built, 1, onRebuilt, 100);
    await vi.advanceTimersByTimeAsync(250);
    expect(onRebuilt).not.toHaveBeenCalled();
    built = 2;
    await vi.advanceTimersByTimeAsync(250);
    expect(onRebuilt).toHaveBeenCalledTimes(1);
    stop();
  });

  it("ошибка сети и пустое время — не пересборка; после stop — тишина", async () => {
    const onRebuilt = vi.fn();
    let fail = true;
    const stop = watchRebuild(async () => { if (fail) throw new Error("сеть"); return null; }, 1, onRebuilt, 100);
    await vi.advanceTimersByTimeAsync(150);
    fail = false;
    await vi.advanceTimersByTimeAsync(150);
    expect(onRebuilt).not.toHaveBeenCalled();
    stop();
    const later = vi.fn();
    const stop2 = watchRebuild(async () => 5, 1, later, 100);
    stop2();
    await vi.advanceTimersByTimeAsync(300);
    expect(later).not.toHaveBeenCalled();
  });
});

describe("watchBuilding", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal("document", { hidden: false, addEventListener: vi.fn(), removeEventListener: vi.fn() });
  });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("ждёт, пока building, и один раз зовёт onDone(true) с новым временем сборки", async () => {
    let now = { built: 1, building: true };
    const onDone = vi.fn();
    const stop = watchBuilding(async () => now, 1, onDone, 100);
    await vi.advanceTimersByTimeAsync(350);
    expect(onDone).not.toHaveBeenCalled();
    now = { built: 2, building: true };  // a build in between: the latest version is still queued
    await vi.advanceTimersByTimeAsync(200);
    expect(onDone).not.toHaveBeenCalled();
    now = { built: 3, building: false };
    await vi.advanceTimersByTimeAsync(500);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(onDone).toHaveBeenCalledWith(true, now);
    stop();
  });

  it("building false без новой сборки два раза подряд — onDone(false); ошибка сети — пропуск", async () => {
    const answers: (Error | { built: number; building: boolean })[] = [
      { built: 1, building: false }, new Error("сеть"), { built: 1, building: true }, { built: 1, building: false }, { built: 1, building: false },
    ];
    const onDone = vi.fn();
    const stop = watchBuilding(async () => {
      const a = answers.length > 1 ? answers.shift()! : answers[0];
      if (a instanceof Error) throw a;
      return a;
    }, 1, onDone, 100);
    await vi.advanceTimersByTimeAsync(450);
    expect(onDone).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(100);
    expect(onDone).toHaveBeenCalledWith(false, { built: 1, building: false });
    stop();
  });

  it("медленный ответ не наслаивает запросы; после stop — тишина", async () => {
    let calls = 0;
    const onDone = vi.fn();
    const stop = watchBuilding(() => { calls++; return new Promise(() => {}); }, 1, onDone, 100);
    await vi.advanceTimersByTimeAsync(550);
    expect(calls).toBe(1);
    stop();
    const later = vi.fn();
    const stop2 = watchBuilding(async () => ({ built: 5, building: false }), 1, later, 100);
    stop2();
    await vi.advanceTimersByTimeAsync(300);
    expect(later).not.toHaveBeenCalled();
  });
});
