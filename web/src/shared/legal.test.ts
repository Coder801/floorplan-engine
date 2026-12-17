import { describe, expect, it } from "vitest";
import { legalDoc, legalHref } from "./legal";

describe("документы сайта по адресу", () => {
  it("/privacy и /terms — документы, со слешем на конце тоже", () => {
    expect(legalDoc("/privacy")).toBe("privacy");
    expect(legalDoc("/terms/")).toBe("terms");
    expect(legalHref("privacy")).toBe("/privacy");
  });

  it("остальное — приложение", () => {
    expect(legalDoc("/")).toBeNull();
    expect(legalDoc("/privacy/x")).toBeNull();
    expect(legalDoc("/admin/")).toBeNull();
    expect(legalDoc("")).toBeNull();
  });
});
