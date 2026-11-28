import { beforeAll, describe, expect, it } from "vitest";
import i18n from "./i18n";
import { personName, shortDate, termKey, termLabel, termText } from "./access";

describe("access", () => {
  beforeAll(() => i18n.changeLanguage("ru"));

  it("says a term in words", () => {
    expect(termText("2026-12-12T12:00:00+00:00", "active", "ru")).toBe("до 12.12.2026");
    expect(termText(null, "active", "ru")).toBe("бессрочно");
    expect(termText("2026-11-01T12:00:00+00:00", "expired", "ru")).toBe("истёк");
  });

  it("names the terms to choose, another number as days", () => {
    expect([7, 30, 90, null].map((d) => termLabel(d))).toEqual(["7 дней", "30 дней", "90 дней", "бессрочно"]);
    expect(termLabel(14)).toBe("14 дн.");
    expect(termKey(null)).toBe("none");
  });

  it("keeps a bad date as is and names a person by what there is", () => {
    expect(shortDate("soon", "ru")).toBe("soon");
    expect(personName({ id: "u3", name: "", email: null, phone: "+380501112233" })).toBe("+380501112233");
  });
});
