import { describe, expect, it } from "vitest";
import { currentRevision, newestFirst, openedRevision, revisionFromUrl, revisionsShown, withRevisionParam } from "./revisions";
import type { Revision, RevisionList } from "./types";

const rev = (number: number, over: Partial<Revision> = {}): Revision => ({
  number, name: `v${number}`, label: null, created_at: "2026-11-28T10:00:00+00:00",
  author: { kind: "user", name: "Анна" }, version: number * 5, current: false, built: true,
  built_at: "2026-11-28T10:00:00+00:00", artifact: true, dxf: "project.dxf", files: ["project.epd"], ...over,
});
const list = (revisions: Revision[], over: Partial<RevisionList> = {}): RevisionList => ({
  revisions, latest_version: 14, fixed: false, can_fix: false, ...over,
});

describe("revisionFromUrl", () => {
  it("reads a positive whole number", () => {
    expect(revisionFromUrl("?revision=2")).toBe(2);
    expect(revisionFromUrl("?tour&revision=12")).toBe(12);
  });
  it("anything else is none", () => {
    for (const s of ["", "?revision=", "?revision=0", "?revision=-1", "?revision=1.5", "?revision=v2"]) {
      expect(revisionFromUrl(s), s).toBeNull();
    }
  });
});

describe("withRevisionParam", () => {
  it("sets and removes the parameter, the hash and other parameters stay", () => {
    expect(withRevisionParam("http://x/#kv42", 2)).toBe("http://x/?revision=2#kv42");
    expect(withRevisionParam("http://x/?tour&revision=2#kv42", 3)).toBe("http://x/?tour=&revision=3#kv42");
    expect(withRevisionParam("http://x/?revision=2#kv42", null)).toBe("http://x/#kv42");
  });
});

describe("openedRevision", () => {
  const l = list([rev(1), rev(2, { current: true })], { fixed: true });
  it("an older revision is read with the parameter", () => expect(openedRevision(l, 1)).toBe(1));
  it("the current one is the live page", () => expect(openedRevision(l, 2)).toBeNull());
  it("an unknown number stays: the server says there is none", () => expect(openedRevision(l, 7)).toBe(7));
  it("no list (the folder viewer) or no parameter — none", () => {
    expect(openedRevision(null, 1)).toBeNull();
    expect(openedRevision(l, null)).toBeNull();
  });
});

describe("the menu", () => {
  it("newest first, the list itself untouched", () => {
    const l = list([rev(1), rev(2)]);
    expect(newestFirst(l).map((r) => r.number)).toEqual([2, 1]);
    expect(l.revisions.map((r) => r.number)).toEqual([1, 2]);
  });
  it("the current state is a revision only when fixed", () => {
    expect(currentRevision(list([rev(1), rev(2, { current: true })], { fixed: true }))?.number).toBe(2);
    expect(currentRevision(list([rev(1)]))).toBeNull();
  });
  it("is shown with something to choose or to fix", () => {
    expect(revisionsShown(null)).toBe(false);
    expect(revisionsShown(list([rev(1, { current: true })], { fixed: true }))).toBe(false);
    expect(revisionsShown(list([rev(1, { current: true })], { fixed: true, can_fix: true }))).toBe(false);
    expect(revisionsShown(list([rev(1)]))).toBe(true);
    expect(revisionsShown(list([], { can_fix: true }))).toBe(true);
    expect(revisionsShown(list([rev(1), rev(2, { current: true })], { fixed: true }))).toBe(true);
  });
});
