import { afterEach, describe, expect, it, vi } from "vitest";
import { fail, stubApi } from "./testApi";
import { ThreadError, threadsApi } from "./threads";

const T = "/api/projects/kv%2042/threads";
const row = { id: "t 1", state: "open", question: null, chain: 1, messages: [], waiting_for: "studio", waiting_for_you: true };

describe("API тредов", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("список — { threads, waiting_for_you }, тред — с цепочкой previous", async () => {
    stubApi({ [`GET ${T}`]: { threads: [row], waiting_for_you: 1 }, [`GET ${T}/t%201`]: { ...row, previous: [] } });
    expect(await threadsApi.list("kv 42")).toEqual({ threads: [row], waiting_for_you: 1 });
    expect(await threadsApi.get("kv 42", "t 1")).toMatchObject({ id: "t 1", previous: [] });
  });

  it("сообщение, принятие и закрытие — POST с телом, ответ — тред", async () => {
    const sent = stubApi({
      [`POST ${T}/t%201/messages`]: { ...row, messages_count: 1 },
      [`POST ${T}/t%201/accept`]: { ...row, state: "checking" },
      [`POST ${T}/t%201/close`]: { ...row, state: "closed" },
    });
    expect(await threadsApi.send("kv 42", "t 1", "у окна")).toMatchObject({ messages_count: 1 });
    expect(await threadsApi.accept("kv 42", "t 1", "m1")).toMatchObject({ state: "checking" });
    await threadsApi.close("kv 42", "t 1");
    expect(await threadsApi.close("kv 42", "t 1", "решено правкой")).toMatchObject({ state: "closed" });
    expect(sent.map((s) => [s.method, s.path.slice(T.length), s.body])).toEqual([
      ["POST", "/t%201/messages", { text: "у окна" }],
      ["POST", "/t%201/accept", { message_id: "m1" }],
      ["POST", "/t%201/close", {}],
      ["POST", "/t%201/close", { comment: "решено правкой" }],
    ]);
  });

  it("общий тред: about — выбранный объект, только когда он есть", async () => {
    const sent = stubApi({ [`POST ${T}`]: row, [`POST ${T}/g1/messages`]: row });
    await threadsApi.general("kv 42", "какая высота?", "point:k_s1");
    await threadsApi.general("kv 42", "можно перенести?");
    await threadsApi.send("kv 42", "g1", "а кабель?", "wire:w3");
    expect(sent.map((s) => [s.path.slice(T.length), s.body])).toEqual([
      ["", { text: "какая высота?", about: "point:k_s1" }],
      ["", { text: "можно перенести?" }],
      ["/g1/messages", { text: "а кабель?", about: "wire:w3" }],
    ]);
  });

  it("вопрос студии от ассистента: «Отправить» — с поправленным текстом или без, «Не надо» — без тела", async () => {
    const sent = stubApi({
      [`POST ${T}/g1/messages/m%202/forward`]: row,
      [`POST ${T}/g1/messages/m%202/forward/dismiss`]: row,
    });
    await threadsApi.forward("kv 42", "g1", "m 2");
    await threadsApi.forward("kv 42", "g1", "m 2", "Когда начнёте?");
    expect(await threadsApi.dismissForward("kv 42", "g1", "m 2")).toMatchObject({ id: "t 1" });
    expect(sent.map((s) => [s.path.slice(T.length), s.body])).toEqual([
      ["/g1/messages/m%202/forward", {}],
      ["/g1/messages/m%202/forward", { text: "Когда начнёте?" }],
      ["/g1/messages/m%202/forward/dismiss", {}],
    ]);
  });

  it("202 с тредом — принято", async () => {
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ ...row, state: "checking" }), { status: 202 }));
    await expect(threadsApi.accept("kv 42", "t1", "m1")).resolves.toMatchObject({ state: "checking" });
  });

  it("отказ — ThreadError со статусом и текстом сервера", async () => {
    stubApi({ [`POST ${T}/t1/accept`]: fail(409, "Тред уже проверяется"), [`GET ${T}`]: fail(404, "Not Found") });
    const refused = await threadsApi.accept("kv 42", "t1", "m1").catch((e: unknown) => e);
    expect(refused).toBeInstanceOf(ThreadError);
    expect((refused as ThreadError).status).toBe(409);
    expect((refused as ThreadError).message).toBe("Тред уже проверяется");
    await expect(threadsApi.list("kv 42")).rejects.toMatchObject({ status: 404 });
  });
});
