import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { themesFor } from "@/shared/consts";
import { useTheme } from "./useTheme";

afterEach(() => {
  localStorage.clear();
  delete document.documentElement.dataset.theme;
});

describe("useTheme", () => {
  it("Sinka is one of the admin's themes only", () => {
    expect(themesFor(false)).toEqual(["system", "light", "dark"]);
    expect(themesFor(true)).toEqual(["system", "light", "dark", "blueprint"]);
  });

  it("the platform owner keeps a saved Sinka", () => {
    localStorage.setItem("theme", "blueprint");
    const { result } = renderHook(() => useTheme(true));
    expect(result.current[0]).toBe("blueprint");
    expect(document.documentElement.dataset.theme).toBe("blueprint");
  });

  it("anyone else with a saved Sinka gets Auto", () => {
    localStorage.setItem("theme", "blueprint");
    const { result } = renderHook(() => useTheme(false));
    expect(result.current[0]).toBe("system");
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });
});
