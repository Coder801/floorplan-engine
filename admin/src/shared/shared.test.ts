import { describe, expect, it } from "vitest";
import { agentOf, applyChange, authorOf, contextOf, nextStatus } from "./feedback";
import { accessDays, ago, contact, date, term, waited, who } from "./format";
import { eventLabel } from "./text";
import { popPlace, tipPlace } from "./place";
import { profileView } from "./profile";
import { href, parse } from "./route";

describe("route", () => {
  it("reads the section, the record and the filter from the hash", () => {
    expect(parse("#/studios/abc")).toMatchObject({ section: "studios", id: "abc" });
    expect(parse("#/events?project=p1").params.get("project")).toBe("p1");
    expect(parse("")).toMatchObject({ section: "summary", id: null });
    expect(parse("#/nope/1").section).toBe("summary");
    expect(parse("#/feedback?status=new")).toMatchObject({ section: "feedback", id: null });
    expect(parse("#/clients")).toMatchObject({ section: "clients", id: null });
  });
  it("writes what it reads", () => {
    const h = href("projects", "a b", { tab: "codes" });
    expect(parse(h)).toMatchObject({ section: "projects", id: "a b" });
    expect(parse(h).params.get("tab")).toBe("codes");
  });
});

describe("format", () => {
  it("shows dates and how long ago", () => {
    expect(date(null)).toBe("—");
    expect(date("2026-11-03T10:05:00", false)).toBe("03.11.2026");
    const now = new Date("2026-11-03T12:00:00").getTime();
    expect(ago("2026-11-03T11:30:00", now)).toBe("30 мин");
    expect(ago("2026-11-01T12:00:00", now)).toBe("2 дн");
  });
  it("does not break on a bad date and keeps old dates as dates", () => {
    expect(date("вчера")).toBe("—");
    expect(ago("вчера")).toBe("—");
    expect(ago(null)).toBe("—");
    const now = new Date("2026-11-03T12:00:00").getTime();
    expect(ago("2026-11-03T11:59:30", now)).toBe("сейчас");
    expect(ago("2026-11-03T09:00:00", now)).toBe("3 ч");
    expect(ago("2026-09-01T12:00:00", now)).toBe("01.09.2026");
  });
  it("shows an access term: until a date, without a term, expired", () => {
    const now = new Date("2026-11-03T12:00:00").getTime();
    expect(term("2026-12-01T12:00:00", now)).toEqual({ text: "до 01.12.2026", expired: false });
    expect(term("2026-11-01T12:00:00", now)).toEqual({ text: "истёк", expired: true });
    expect(term(null, now)).toEqual({ text: "бессрочно", expired: false });
    expect(term("вчера", now)).toEqual({ text: "—", expired: false });
    expect(accessDays(90)).toBe("доступ 90 дн.");
    expect(accessDays(null)).toBe("бессрочно");
  });
  it("says how long a project waits in the queue", () => {
    expect(waited(30)).toBe("0 мин");
    expect(waited(12 * 60)).toBe("12 мин");
    expect(waited(3 * 3600)).toBe("3 ч");
    expect(waited(3 * 3600 + 20 * 60)).toBe("3 ч 20 мин");
    expect(waited(2 * 86400)).toBe("2 дн");
    expect(waited(2 * 86400 + 4 * 3600 + 59)).toBe("2 дн 4 ч");
  });
  it("names the plan and intake events with their change", () => {
    expect(eventLabel("admin_studio_plan", { from: "free", to: "pro" })).toBe("Тариф: бесплатный → платный");
    expect(eventLabel("admin_intake", { from: "queued", to: "ready" })).toBe("Разбор: готов");
    expect(eventLabel("admin_sources_delete", {})).toBe("исходники удалены");
  });
  it("names a person by what is known", () => {
    expect(who({ name: "", email: null, phone: "+380" })).toBe("+380");
    expect(who(null)).toBe("—");
    expect(who({ name: "", email: null, phone: null })).toBe("без имени");
    expect(contact({ email: "a@b.c", phone: null })).toBe("a@b.c");
    expect(contact({ email: "a@b.c", phone: "+380" })).toBe("a@b.c · +380");
    expect(contact({ email: null, phone: null })).toBe("—");
  });
});

describe("feedback", () => {
  const item = (id: string, status: "new" | "seen" | "done") => ({
    id, status, created_at: null, kind: "bug" as const, text: "т", admin_note: null, context: null, author: null, project: null, photos: [],
  });
  it("moves new → seen → done and stops", () => {
    expect(nextStatus("new")).toBe("seen");
    expect(nextStatus("seen")).toBe("done");
    expect(nextStatus("done")).toBeNull();
  });
  it("names the author by what is known", () => {
    expect(authorOf(null)).toBe("—");
    expect(authorOf({ name: "Иван", email: "i@x" })).toBe("Иван");
    expect(authorOf({ email: "i@x" })).toBe("i@x");
    expect(authorOf({ code_label: "Петров" })).toBe("код «Петров»");
    expect(authorOf({})).toBe("—");
  });
  it("shows the context in a fixed order without empty values", () => {
    expect(contextOf(null)).toEqual([]);
    expect(contextOf({ path: "/#kv", sheet: "plan", version: "", viewport: "1440×900", user_agent: "UA" }))
      .toEqual(["лист: plan", "экран: 1440×900", "адрес: /#kv"]);
    expect(agentOf({ user_agent: "UA" })).toBe("UA");
    expect(agentOf({ user_agent: 5 })).toBe("");
    expect(agentOf(null)).toBe("");
  });
  it("puts a changed item back and moves the counts", () => {
    const page = { items: [item("a", "new"), item("b", "new")], total: 2, counts: { new: 2, seen: 0, done: 1 } };
    const next = applyChange(page, { ...item("a", "seen"), admin_note: "смотрю" });
    expect(next.items.map((i) => i.status)).toEqual(["seen", "new"]);
    expect(next.items[0].admin_note).toBe("смотрю");
    expect(next.counts).toEqual({ new: 1, seen: 1, done: 1 });
    expect(page.counts.new).toBe(2);  // the old page is not changed
    // A note only: the counts stay
    expect(applyChange(page, { ...item("b", "new"), admin_note: "x" }).counts).toEqual(page.counts);
  });
});

describe("place", () => {
  const button = { left: 500, right: 528, top: 100, bottom: 128 };
  it("puts a tooltip centred under the button, inside the screen, above it at the bottom", () => {
    expect(tipPlace(button, 80, 1000, 800)).toEqual({ left: 474, top: 134 });
    expect(tipPlace({ ...button, left: 0, right: 28 }, 80, 1000, 800).left).toBe(8);
    expect(tipPlace({ ...button, left: 972, right: 1000 }, 80, 1000, 800).left).toBe(912);
    expect(tipPlace({ ...button, top: 770, bottom: 798 }, 80, 1000, 800)).toEqual({ left: 474, bottom: 36 });
  });
  it("puts a confirmation under the button with the right edges together, above it at the bottom", () => {
    expect(popPlace(button, 1000, 800)).toEqual({ right: 472, maxWidth: 520, top: 134 });
    expect(popPlace({ ...button, left: 990, right: 1018 }, 1000, 800).right).toBe(8);
    expect(popPlace({ ...button, top: 740, bottom: 768 }, 1000, 800)).toMatchObject({ bottom: 66 });
  });
});

describe("profileView", () => {
  it("reads a flat part as lines and a nested one as JSON", () => {
    expect(profileView("Р")).toEqual({ kind: "lines", lines: [["", "Р"]] });
    expect(profileView({ name: "ООО Ампер", code: 42, vat: false, note: null })).toEqual({
      kind: "lines", lines: [["name", "ООО Ампер"], ["code", "42"], ["vat", "нет"], ["note", "—"]],
    });
    const nested = [{ role: "ГИП", name: "Иван" }];
    expect(profileView(nested)).toEqual({ kind: "json", text: JSON.stringify(nested, null, 2) });
    expect(profileView({ a: { b: 1 } }).kind).toBe("json");
  });
});
