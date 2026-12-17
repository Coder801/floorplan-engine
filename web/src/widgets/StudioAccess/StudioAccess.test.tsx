import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { fail, stubApi } from "@/shared/testApi";
import { StudioAccess } from "./index";
import { accessPage } from "./mock";

const GET = "GET /api/studio/access";
const row = (text: string) => screen.getByText(text).closest("li") as HTMLElement;

describe("StudioAccess", () => {
  it("shows the team, the projects with their people and codes and the invites", async () => {
    stubApi({ [GET]: accessPage() });
    render(<StudioAccess />);
    expect(await screen.findByText("Ссылка-приглашение действует 7 дней. Срок — сколько человек сохраняет доступ после того, как принял приглашение.")).toBeInTheDocument();
    const team = screen.getByRole("region", { name: "Команда студии" });
    expect(within(team).getByText("владелец")).toBeInTheDocument();
    // The owner (you) has no buttons; the designer switches to installer
    expect(within(row("ivan@example.com")).queryByRole("button")).toBeNull();
    expect(within(row("oleg@example.com")).getByRole("button", { name: "Сделать монтажником" })).toBeInTheDocument();
    expect(within(team).getByText("+380501112233")).toBeInTheDocument();

    // Two projects: none open until chosen
    expect(screen.queryByText("Мария")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Квартира на Подоле/ }));
    expect(within(row("Мария")).getByText("до 12.12.2026")).toBeInTheDocument();
    expect(within(row("Пётр")).getByText("истёк")).toBeInTheDocument();
    expect(within(row("Пётр")).getByRole("button", { name: "Продлить" })).toBeInTheDocument();
    expect(screen.getByText("K7Q2-M9XA")).toBeInTheDocument();
    expect(within(row("Старый")).getByText("отозван")).toBeInTheDocument();
    expect(within(row("Старый")).queryByRole("button")).toBeNull();

    const invites = screen.getByRole("region", { name: "Приглашения" });
    expect(within(invites).getAllByRole("listitem")).toHaveLength(4);
    expect(within(row("new@example.com")).getByText("действует")).toBeInTheDocument();
    expect(within(invites).getByText("ссылка до 27.11.2026 · доступ: 30 дней · пригласил(а) Олег")).toBeInTheDocument();
    expect(within(invites).getAllByRole("button", { name: "Отозвать" })).toHaveLength(1);
  });

  it("invites to the studio and shows the link once", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ [GET]: accessPage(), "POST /api/studio/invites": { url: "https://shtroba.app/invite/abc" } });
    render(<StudioAccess />);
    await user.click(await screen.findByRole("button", { name: "Пригласить в студию" }));
    const form = screen.getByRole("form", { name: "Пригласить в студию" });
    await user.click(within(form).getByRole("radio", { name: "монтажник" }));
    await user.type(within(form).getByRole("textbox", { name: "Почта (необязательно)" }), "a@b.c");
    await user.click(within(form).getByRole("button", { name: "Создать ссылку" }));
    const link = await screen.findByRole("textbox", { name: "Ссылка-приглашение" });
    expect(link).toHaveValue("https://shtroba.app/invite/abc");
    expect(sent.find((s) => s.method === "POST")?.body).toEqual({ role: "installer", email: "a@b.c" });
    await user.click(screen.getByRole("button", { name: "Копировать" }));
    expect(await navigator.clipboard.readText()).toBe("https://shtroba.app/invite/abc");
    expect(screen.getByRole("button", { name: "Скопировано" })).toBeInTheDocument();
    // The list of invites is fetched again; "Done" closes the link for good
    expect(sent.filter((s) => s.method === "GET")).toHaveLength(2);
    await user.click(screen.getByRole("button", { name: "Готово" }));
    expect(screen.queryByDisplayValue("https://shtroba.app/invite/abc")).toBeNull();
    expect(screen.getByRole("button", { name: "Пригласить в студию" })).toBeInTheDocument();
  });

  it("invites to a project with a term and makes an access code", async () => {
    const user = userEvent.setup();
    const sent = stubApi({
      [GET]: accessPage({ projects: [accessPage().projects[1]] }),
      "POST /api/studio/projects/p2/invites": { url: "https://shtroba.app/invite/x" },
      "POST /api/studio/projects/p2/codes": { code: "ZZ11-QQ22" },
    });
    render(<StudioAccess />);
    // A single project is open at once
    expect(await screen.findByText("Пока никого: пригласите заказчика или монтажника.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Пригласить в проект" }));
    await user.click(screen.getByRole("radio", { name: "90 дней" }));
    await user.click(screen.getByRole("button", { name: "Создать ссылку" }));
    expect(await screen.findByDisplayValue("https://shtroba.app/invite/x")).toBeInTheDocument();
    expect(sent.find((s) => s.path.endsWith("/invites"))?.body).toEqual({ role: "client", access_days: 90 });
    await user.click(screen.getByRole("button", { name: "Готово" }));

    await user.click(screen.getByRole("button", { name: "Код доступа" }));
    const create = screen.getByRole("button", { name: "Создать код" });
    expect(create).toBeDisabled();
    expect(screen.queryByRole("radio", { name: "бессрочно" })).toBeNull();
    await user.click(screen.getByRole("radio", { name: "заказчик" }));
    await user.click(screen.getByRole("radio", { name: "30 дней" }));
    await user.type(screen.getByRole("textbox", { name: /Для кого/ }), "Сосед");
    await user.click(create);
    expect(await screen.findByDisplayValue("ZZ11-QQ22")).toBeInTheDocument();
    expect(sent.find((s) => s.path.endsWith("/codes"))?.body).toEqual({ label: "Сосед", role: "client_code", days: 30 });
  });

  it("a free space has no «Invite to the project», codes stay; a refused invite says it is paid", async () => {
    const user = userEvent.setup();
    stubApi({
      [GET]: accessPage(),
      "POST /api/studio/invites": fail(403, "приглашения — в платной версии", "plan_required"),
    });
    render(<StudioAccess invite={false} />);
    await user.click(await screen.findByRole("button", { name: /Квартира на Подоле/ }));
    expect(screen.queryByRole("button", { name: "Пригласить в проект" })).toBeNull();
    expect(screen.getByRole("button", { name: "Код доступа" })).toBeInTheDocument();
    expect(screen.getByText("Приглашать в проект можно в платной версии. Коды доступа работают.")).toBeInTheDocument();
    // An invite the server refuses for the plan: the interface words, not the server text
    await user.click(screen.getByRole("button", { name: "Пригласить в студию" }));
    await user.click(within(screen.getByRole("form", { name: "Пригласить в студию" })).getByRole("button", { name: "Создать ссылку" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Приглашения — в платной версии. Напишите нам, чтобы подключить.");
  });

  it("extends an expired term and applies the answer", async () => {
    const user = userEvent.setup();
    const after = accessPage();
    after.projects[0].members[1] = { ...after.projects[0].members[1], expires: null, state: "active" };
    const sent = stubApi({ [GET]: accessPage(), "PATCH /api/studio/projects/p1/members/m1": after });
    render(<StudioAccess />);
    await user.click(await screen.findByRole("button", { name: /Квартира на Подоле/ }));
    await user.click(within(row("Пётр")).getByRole("button", { name: "Продлить" }));
    await user.click(screen.getByRole("radio", { name: "бессрочно" }));
    expect(sent.at(-1)).toMatchObject({ method: "PATCH", body: { access_days: null } });
    expect(await within(row("Пётр")).findByText("бессрочно")).toBeInTheDocument();
    expect(within(row("Пётр")).queryByRole("radiogroup")).toBeNull();
  });

  it("revokes a code and an invite", async () => {
    const user = userEvent.setup();
    const revoked = accessPage();
    revoked.invites[0] = { ...revoked.invites[0], state: "revoked" };
    const sent = stubApi({
      [GET]: accessPage(),
      "DELETE /api/studio/invites/i1": revoked,
      "DELETE /api/studio/projects/p1/codes/k1": accessPage(),
    });
    render(<StudioAccess />);
    await user.click(within(await screen.findByRole("region", { name: "Приглашения" })).getByRole("button", { name: "Отозвать" }));
    expect(await within(row("new@example.com")).findByText("отозвано")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Квартира на Подоле/ }));
    await user.click(within(row("Прораб")).getByRole("button", { name: "Отозвать" }));
    expect(sent.map((s) => `${s.method} ${s.path}`)).toContain("DELETE /api/studio/projects/p1/codes/k1");
  });

  it("asks before removing a member and shows the server refusal next to it", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ [GET]: accessPage(), "DELETE /api/studio/members/u2": fail(409, "Нельзя убрать единственного проектировщика") });
    render(<StudioAccess />);
    await screen.findByText("oleg@example.com");
    await user.click(within(row("oleg@example.com")).getByRole("button", { name: "Убрать" }));
    expect(screen.getByText("Убрать Олег? Доступ пропадёт сразу.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Отмена" }));
    expect(sent.some((s) => s.method === "DELETE")).toBe(false);
    await user.click(within(row("oleg@example.com")).getByRole("button", { name: "Убрать" }));
    await user.click(within(row("oleg@example.com")).getByRole("button", { name: "Убрать" }));
    expect(await within(row("oleg@example.com")).findByRole("alert")).toHaveTextContent("Нельзя убрать единственного проектировщика");
  });

  it("changes a role in one tap", async () => {
    const user = userEvent.setup();
    const after = accessPage();
    after.members[1] = { ...after.members[1], role: "installer" };
    const sent = stubApi({ [GET]: accessPage(), "PATCH /api/studio/members/u2": after });
    render(<StudioAccess />);
    await user.click(await screen.findByRole("button", { name: "Сделать монтажником" }));
    expect(sent.at(-1)).toMatchObject({ method: "PATCH", body: { role: "installer" } });
    expect(await within(row("oleg@example.com")).findByRole("button", { name: "Сделать проектировщиком" })).toBeInTheDocument();
  });

  it("shows a load error", async () => {
    stubApi({ [GET]: fail(403, "Доступ раздают владелец и проектировщики") });
    render(<StudioAccess />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Доступ раздают владелец и проектировщики");
  });
});
