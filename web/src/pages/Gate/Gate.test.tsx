import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fail, stubApi } from "@/shared/testApi";
import { me, user } from "@/shared/testData";
import type { Account } from "@/widgets/Settings";
import { Gate } from "./index";

const inside = vi.fn((account: Account | null) => <p>Проекты{account ? `: ${account.name}` : ""}</p>);
beforeEach(() => inside.mockClear());

describe("Gate", () => {
  it("is open when login is off on the server", async () => {
    stubApi({ "GET /api/auth/me": { auth: false } });
    render(<Gate>{inside}</Gate>);
    expect(screen.getByText("Загрузка…")).toBeInTheDocument();
    expect(await screen.findByText("Проекты")).toBeInTheDocument();
    expect(inside).toHaveBeenLastCalledWith(null);
  });

  it("lets a logged-in person in with their account", async () => {
    stubApi({ "GET /api/auth/me": me({ feedback: true }) });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByText("Проекты: Иван")).toBeInTheDocument();
    expect(inside.mock.lastCall?.[0]).toMatchObject({ id: "u1", plan: "pro", space: "Ампер", visitor: false, code: false, feedback: true, prices: true });
  });

  it("passes no price-list right to an installer", async () => {
    stubApi({ "GET /api/auth/me": me({ user: user({ prices: false }) }) });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByText("Проекты: Иван")).toBeInTheDocument();
    expect(inside.mock.lastCall?.[0]).toMatchObject({ plan: "pro", prices: false });
  });

  it("passes the access right of an owner or designer", async () => {
    stubApi({ "GET /api/auth/me": me({ user: user({ access: true }) }) });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByText("Проекты: Иван")).toBeInTheDocument();
    expect(inside.mock.lastCall?.[0]).toMatchObject({ access: true });
  });

  it("shows only the configured ways in; no way says so", async () => {
    stubApi({ "GET /api/auth/me": { auth: true, user: null, google: true, email: true } });
    const { unmount } = render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("heading", { level: 1, name: "Вход" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Продолжить с Google" })).toHaveAttribute("href", "/api/auth/google/login");
    expect(screen.getByRole("textbox", { name: "Почта" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Войти через Telegram" })).toBeNull();
    expect(screen.getByRole("button", { name: "Почему без паролей?" })).toBeInTheDocument();
    expect(inside).not.toHaveBeenCalled();
    unmount();

    stubApi({ "GET /api/auth/me": { auth: true, user: null } });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByText("Вход через Telegram, Google и почту ещё не настроен на сервере.")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Код проекта" })).toBeInTheDocument();
  });

  const full = { auth: true, user: null, upload: true, telegram: true, email: true };

  it("two tabs when the server takes uploads: the new one is open and leads to /upload", async () => {
    const userEv = userEvent.setup();
    stubApi({ "GET /api/auth/me": full });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("heading", { level: 1, name: "С чего начнём?" })).toBeInTheDocument();
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["Я здесь впервые", "У меня есть проект"]);
    expect(screen.getByRole("tab", { name: "Я здесь впервые" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("link", { name: "Загрузить проект" })).toHaveAttribute("href", "/upload");
    expect(screen.queryByRole("textbox", { name: "Код проекта" })).toBeNull();

    await userEv.click(screen.getByRole("tab", { name: "У меня есть проект" }));
    const panel = within(screen.getByRole("tabpanel", { name: "У меня есть проект" }));
    expect(panel.getByRole("textbox", { name: "Код проекта" })).toBeInTheDocument();
    expect(panel.getByRole("button", { name: "Войти через Telegram" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Загрузить проект" })).toBeNull();
    expect(panel.queryByRole("textbox", { name: "Почта" })).toBeNull();
    await userEv.click(panel.getByRole("button", { name: "Войти по почте" }));
    expect(panel.getByRole("textbox", { name: "Почта" })).toHaveFocus();
  });

  it("opens on the tab used last in this browser", async () => {
    const userEv = userEvent.setup();
    stubApi({ "GET /api/auth/me": full });
    const first = render(<Gate>{inside}</Gate>);
    await userEv.click(await screen.findByRole("tab", { name: "У меня есть проект" }));
    first.unmount();
    const second = render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("tab", { name: "У меня есть проект" })).toHaveAttribute("aria-selected", "true");
    await userEv.click(screen.getByRole("tab", { name: "Я здесь впервые" }));
    second.unmount();
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("tab", { name: "Я здесь впервые" })).toHaveAttribute("aria-selected", "true");
  });

  it.each([
    ["an account", me()],
    ["an access code", { auth: true, user: null, code: { name: "Иван", project: "kv42" } }],
  ])("after a login by %s the next one opens on the project tab", async (_, logged) => {
    stubApi({ "GET /api/auth/me": logged });
    const { unmount } = render(<Gate>{inside}</Gate>);
    expect(await screen.findByText("Проекты: Иван")).toBeInTheDocument();
    unmount();
    stubApi({ "GET /api/auth/me": full });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("tab", { name: "У меня есть проект" })).toHaveAttribute("aria-selected", "true");
  });

  it("«Создать аккаунт» opens the project tab at the account login", async () => {
    const userEv = userEvent.setup();
    stubApi({ "GET /api/auth/me": full });
    render(<Gate>{inside}</Gate>);
    await userEv.click(await screen.findByRole("button", { name: "Создать аккаунт" }));
    expect(screen.getByRole("tab", { name: "У меня есть проект" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("region", { name: "Войти в аккаунт" })).toHaveFocus();
  });

  it("switching tabs keeps the typed code and the step of the e-mail login", async () => {
    const userEv = userEvent.setup();
    stubApi({ "GET /api/auth/me": full, "POST /api/auth/email/start": { sent: true, resend_in: 0 } });
    render(<Gate>{inside}</Gate>);
    await userEv.click(await screen.findByRole("tab", { name: "У меня есть проект" }));
    await userEv.type(screen.getByRole("textbox", { name: "Код проекта" }), "K7Q2");
    await userEv.click(screen.getByRole("button", { name: "Войти по почте" }));
    await userEv.type(screen.getByRole("textbox", { name: "Почта" }), "ivan@example.com{Enter}");
    await userEv.type(await screen.findByRole("textbox", { name: "Код из письма" }), "123");
    await userEv.click(screen.getByRole("tab", { name: "Я здесь впервые" }));
    expect(screen.queryByRole("textbox", { name: "Код из письма" })).toBeNull();
    await userEv.click(screen.getByRole("tab", { name: "У меня есть проект" }));
    expect(screen.getByRole("textbox", { name: "Код проекта" })).toHaveValue("K7Q2");
    expect(screen.getByRole("textbox", { name: "Код из письма" })).toHaveValue("123");
  });

  it("a started Telegram login goes on under the other tab", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(window, "open").mockReturnValue(null);
    const userEv = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    let done = false;
    stubApi({
      "GET /api/auth/me": () => (done ? me() : full),
      "POST /api/auth/telegram/start": { token: "tick", url: "https://t.me/bot?start=tick", expires_in: 600 },
      "GET /api/auth/telegram/status": () => { done = true; return { status: "done" }; },
    });
    render(<Gate>{inside}</Gate>);
    await userEv.click(await screen.findByRole("tab", { name: "У меня есть проект" }));
    await userEv.click(screen.getByRole("button", { name: "Войти через Telegram" }));
    expect(await screen.findByRole("status")).toBeInTheDocument();
    await userEv.click(screen.getByRole("tab", { name: "Я здесь впервые" }));
    await act(() => vi.advanceTimersByTimeAsync(2100));
    expect(await screen.findByText("Проекты: Иван")).toBeInTheDocument();
  });

  it("after a failed login the project tab is open, with the error above", async () => {
    history.replaceState(null, "", "/?auth_error=Google%20отказал");
    stubApi({ "GET /api/auth/me": { ...full, google: true } });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("alert")).toHaveTextContent("Google отказал");
    expect(screen.getByRole("link", { name: "Продолжить с Google" })).toBeInTheDocument();
  });

  it("with the upload but no account login the new window does not offer an account", async () => {
    stubApi({ "GET /api/auth/me": { auth: true, user: null, upload: true } });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("link", { name: "Загрузить проект" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Создать аккаунт" })).toBeNull();
    expect(screen.getByText("Вход через Telegram, Google и почту ещё не настроен на сервере.")).toBeInTheDocument();
  });

  it("one window when the server takes no uploads: a new person is told the account creates itself", async () => {
    stubApi({ "GET /api/auth/me": { auth: true, user: null, email: true } });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("heading", { level: 1, name: "Вход" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Загрузить проект" })).toBeNull();
    expect(screen.queryByRole("tab")).toBeNull();
    expect(screen.getByText("Аккаунта ещё нет? Он создастся при первом входе.")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Код проекта" })).toBeInTheDocument();
  });

  it("says by the code field that the access code was revoked", async () => {
    stubApi({ "GET /api/auth/me": { auth: true, user: null, code: null, code_revoked: true, upload: true } });
    render(<Gate>{inside}</Gate>);
    const byCode = within(await screen.findByRole("region", { name: "Открыть по коду" }));
    expect(byCode.getByRole("alert")).toHaveTextContent("Ваш код отозван. Попросите у студии новый.");
    expect(byCode.getByRole("textbox", { name: "Код проекта" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "У меня есть проект" })).toHaveAttribute("aria-selected", "true");
    expect(inside).not.toHaveBeenCalled();
  });

  it("an invite leaves one window with the account first, without the upload", async () => {
    history.replaceState(null, "", "/?invite=tok#");
    stubApi({
      "GET /api/auth/me": { auth: true, user: null, email: true, upload: true },
      "GET /api/invites/tok": { role: "client", project: "Квартира 42" },
    });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByText(/Войдите, чтобы принять приглашение/)).toBeInTheDocument();
    expect(screen.queryByRole("tab")).toBeNull();
    expect(screen.getByRole("textbox", { name: "Почта" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Загрузить проект" })).toBeNull();
    expect(screen.getAllByRole("region").map((r) => r.querySelector("h2")?.textContent)).toEqual(["Войти в аккаунт", "Открыть по коду"]);
  });

  it("an access code opens its project", async () => {
    const user = userEvent.setup();
    let calls = 0;
    stubApi({
      "GET /api/auth/me": () => (++calls === 1 ? { auth: true, user: null } : { auth: true, code: { project: "p1", name: "Иван" } }),
      "POST /api/auth/code": { ok: true, project: "p1" },
    });
    render(<Gate>{inside}</Gate>);
    await user.type(await screen.findByRole("textbox", { name: "Код проекта" }), "K7Q2MXAB{Enter}");
    expect(await screen.findByText("Проекты: Иван")).toBeInTheDocument();
    expect(location.hash).toBe("#p1");
    expect(inside.mock.lastCall?.[0]).toMatchObject({ code: true, id: null });
  });

  it("says who invited and accepts the invite after login", async () => {
    history.replaceState(null, "", "/?invite=tok#");
    let calls = 0;
    const sent = stubApi({
      "GET /api/auth/me": () => (++calls === 1 ? { auth: true, user: null, google: true } : me()),
      "GET /api/invites/tok": { role: "installer", project: "Квартира 42" },
      "POST /api/invites/tok/accept": { role: "installer", project: "p1" },
    });
    const { unmount } = render(<Gate>{inside}</Gate>);
    expect(await screen.findByText(/Вас пригласили в проект «Квартира 42» как монтажник/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Продолжить с Google" })).toHaveAttribute("href", "/api/auth/google/login?invite=tok");
    unmount();

    render(<Gate>{inside}</Gate>);  // back from Google: logged in now
    await vi.waitFor(() => expect(sent.some((r) => r.path === "/api/invites/tok/accept")).toBe(true));
    await vi.waitFor(() => expect(location.search).toBe(""));
    expect(location.hash).toBe("#p1");
  });

  it("shows a login error from the address", async () => {
    history.replaceState(null, "", "/?auth_error=Google%20отказал");
    stubApi({ "GET /api/auth/me": { auth: true, user: null } });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("alert")).toHaveTextContent("Google отказал");
  });

  it("the first login asks who you are: «Мой ремонт» at once, a firm by its form", async () => {
    const userEv = userEvent.setup();
    let chosen = false;
    const sent = stubApi({
      "GET /api/auth/me": () => (chosen ? me() : me({ user: user({ account_type: null, space: null }) })),
      "POST /api/auth/account-type": () => { chosen = true; return user({ account_type: "client" }); },
    });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("heading", { level: 1, name: "Кто вы?" })).toBeInTheDocument();
    await userEv.click(screen.getByRole("button", { name: /Фирма/ }));
    expect(screen.getByRole("heading", { level: 1, name: "Регистрация фирмы" })).toBeInTheDocument();
    await userEv.click(screen.getByRole("button", { name: "Назад" }));
    await userEv.click(screen.getByRole("button", { name: /Мой ремонт/ }));
    expect(sent.find((r) => r.method === "POST")?.body).toEqual({ type: "client" });
    expect(await screen.findByText("Проекты: Иван")).toBeInTheDocument();
  });

  it("with signup «personal» there is no choice: the account becomes «Мой ремонт» by itself", async () => {
    let chosen = false;
    const sent = stubApi({
      "GET /api/auth/me": () => (chosen
        ? me({ signup: "personal", user: user({ account_type: "client", space: { kind: "personal", name: "", business: null, city: "" } }) })
        : me({ signup: "personal", user: user({ account_type: null, space: null }) })),
      "POST /api/auth/account-type": () => { chosen = true; return user({ account_type: "client" }); },
    });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByText("Проекты: Иван")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Кто вы?" })).toBeNull();
    expect(sent.filter((r) => r.method === "POST")).toEqual([{ method: "POST", path: "/api/auth/account-type", body: { type: "client" } }]);
    expect(inside.mock.lastCall?.[0]).toMatchObject({ plan: "client", personal: true });
  });

  it("with signup «any» the choice stays", async () => {
    stubApi({ "GET /api/auth/me": me({ signup: "any", user: user({ account_type: null, space: null }) }) });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("heading", { level: 1, name: "Кто вы?" })).toBeInTheDocument();
  });

  it("the login card links the privacy policy and the terms", async () => {
    stubApi({ "GET /api/auth/me": { auth: true, user: null, email: true } });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("link", { name: "Политика конфиденциальности" })).toHaveAttribute("href", "/privacy");
    expect(screen.getByRole("link", { name: "Условия использования" })).toHaveAttribute("href", "/terms");
  });

  it("passes the plan of the own space and a way back after deleting the account", async () => {
    let gone = false;
    stubApi({ "GET /api/auth/me": () => (gone ? { auth: true, user: null, email: true } : me({ plan: "free" })) });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByText("Проекты: Иван")).toBeInTheDocument();
    const account = inside.mock.lastCall![0]!;
    expect(account.spacePlan).toBe("free");
    gone = true;
    act(() => account.deleted!());
    expect(await screen.findByRole("heading", { level: 1, name: "Вход" })).toBeInTheDocument();
  });

  it("logs out from the account step", async () => {
    const userEv = userEvent.setup();
    const sent = stubApi({
      "GET /api/auth/me": me({ user: user({ account_type: null }) }),
      "POST /api/auth/logout": { ok: true },
    });
    render(<Gate>{inside}</Gate>);
    await userEv.click(await screen.findByRole("button", { name: "Выйти" }));
    expect(sent.some((r) => r.path === "/api/auth/logout")).toBe(true);
  });

  it("debug ways in: development login and a guest", async () => {
    const userEv = userEvent.setup();
    const sent = stubApi({
      "GET /api/auth/me": { auth: true, user: null, dev: true, visitor_allowed: true },
      "POST /api/auth/visitor": fail(403, "Гостей нет"),
    });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByRole("button", { name: "Зайти для разработки" })).toBeInTheDocument();
    await userEv.click(screen.getByRole("button", { name: "Войти как гость (отладка)" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Гостей нет");
    expect(sent.some((r) => r.path === "/api/auth/visitor")).toBe(true);
  });

  it("a failed check of the login shows the error", async () => {
    stubApi({ "GET /api/auth/me": fail(502, "Сервер недоступен") });
    render(<Gate>{inside}</Gate>);
    expect(await screen.findByText("Сервер недоступен")).toBeInTheDocument();
  });
});
