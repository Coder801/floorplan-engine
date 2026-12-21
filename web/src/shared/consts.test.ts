import { describe, expect, it } from "vitest";
import { drawerTabsOf } from "./consts";

describe("header panels", () => {
  it("one set for everyone; notes only where the server has them", () => {
    expect(drawerTabsOf()).toEqual(["questions", "sources", "project"]);
    expect(drawerTabsOf(true)).toEqual(["questions", "notes", "sources", "project"]);
  });
});
