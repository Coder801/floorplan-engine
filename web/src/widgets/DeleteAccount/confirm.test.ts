import { describe, expect, it } from "vitest";
import { confirmTarget, confirms } from "./confirm";

describe("подтверждение удаления аккаунта", () => {
  it("почта, без неё — телефон, без обоих — нечего вводить", () => {
    expect(confirmTarget("a@b.c", "+380")).toEqual({ kind: "email", value: "a@b.c" });
    expect(confirmTarget(null, "+380501234567")).toEqual({ kind: "phone", value: "+380501234567" });
    expect(confirmTarget(null, null)).toBeNull();
  });

  it("совпадение точное, пробелы по краям не мешают", () => {
    const t = confirmTarget("ivan@example.com", null);
    expect(confirms(" ivan@example.com ", t)).toBe(true);
    expect(confirms("Ivan@example.com", t)).toBe(false);
    expect(confirms("ivan@example", t)).toBe(false);
    expect(confirms("anything", null)).toBe(false);
  });
});
