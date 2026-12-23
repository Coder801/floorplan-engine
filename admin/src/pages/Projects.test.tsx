import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { fail, stubApi } from "@/shared/testApi";
import { invite, person, projectDetail, projectMember, projectRow, userRow } from "@/shared/testData";
import { ProjectList, ProjectView } from "./Projects";

const ivan = person({ id: "u1", name: "Иван" });
const DETAIL = "GET /api/admin/projects/p1";

describe("ProjectList", () => {
  it("lists projects as links and filters by folder, name or studio", async () => {
    const user = userEvent.setup();
    stubApi({
      "GET /api/admin/projects": [
        projectRow(),
        projectRow({ id: "p2", slug: "dacha", name: "Дача", studio: { id: "s2", name: "Вольт" } }),
      ],
    });
    render(<ProjectList id="p2" version={0} />);
    expect(await screen.findByRole("link", { name: /nahirna-16/ })).toHaveAttribute("href", "#/projects/p1");
    await user.type(screen.getByPlaceholderText("Папка, название или студия"), "вольт");
    expect(screen.queryByRole("link", { name: /nahirna-16/ })).toBeNull();
    expect(screen.getByRole("link", { name: /dacha/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /dacha/ })).toHaveTextContent("Электрика, Сантехника");
  });
});

describe("ProjectView", () => {
  it("shows the project with its sections and empty states", async () => {
    stubApi({ [DETAIL]: projectDetail() });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("nahirna-16 · Квартира на Нагорной");
    expect(screen.getByRole("link", { name: "«Ампер»" })).toHaveAttribute("href", "#/studios/s1");
    expect(screen.getByRole("link", { name: "журнал" })).toHaveAttribute("href", "#/events?project=p1");
    expect(screen.getByText("Только студия проекта")).toBeInTheDocument();
    expect(screen.getByText("Кодов нет")).toBeInTheDocument();
    expect(screen.getByText("Приглашений нет")).toBeInTheDocument();
    expect(screen.getByText("Доступа поддержки нет")).toBeInTheDocument();
  });

  it("ticks a service and saves the list at once, in catalogue order", async () => {
    const user = userEvent.setup();
    const sent = stubApi({
      [DETAIL]: projectDetail({ services: ["plumbing"] }),
      "PUT /api/admin/projects/p1/services": projectDetail({ services: ["electrical", "plumbing"] }),
    });
    const onChanged = vi.fn();
    render(<ProjectView id="p1" onChanged={onChanged} />);
    const electrical = await screen.findByRole("checkbox", { name: "Электрика" });
    expect(electrical).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Сантехника" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: /Монтаж\/демонтаж.*скоро/ })).not.toBeChecked();
    await user.click(electrical);
    expect(sent.at(-1)).toMatchObject({ method: "PUT", body: { services: ["electrical", "plumbing"] } });
    expect(await screen.findByRole("checkbox", { name: "Электрика" })).toBeChecked();
    expect(onChanged).toHaveBeenCalledOnce();
  });

  it("unticks a service; a refusal is shown and the tick stays", async () => {
    const user = userEvent.setup();
    const sent = stubApi({
      [DETAIL]: projectDetail(),
      "PUT /api/admin/projects/p1/services": fail(409, "нужен хотя бы один сервис"),
    });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("checkbox", { name: "Сантехника" }));
    expect(sent.at(-1)?.body).toEqual({ services: ["electrical"] });
    expect(await screen.findByRole("alert")).toHaveTextContent("нужен хотя бы один сервис");
    expect(screen.getByRole("checkbox", { name: "Сантехника" })).toBeChecked();
  });

  it("a service switched off in code is greyed out with a note and cannot be ticked", async () => {
    stubApi({ [DETAIL]: projectDetail({ services: ["electrical"], services_off: ["plumbing"] }) });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    const plumbing = await screen.findByRole("checkbox", { name: /Сантехника.*пока выключена/ });
    expect(plumbing).toBeDisabled();
    expect(plumbing).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Электрика" })).toBeEnabled();
  });

  it("an old server without services: every tick is on", async () => {
    stubApi({ [DETAIL]: projectDetail({ services: undefined }) });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    expect(await screen.findByRole("checkbox", { name: "Электрика" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Сантехника" })).toBeChecked();
  });

  it("the chat assistant: switched off at once, another limit by the button, an empty field is the default", async () => {
    const user = userEvent.setup();
    const on = { on: true, limit_usd: 2, default_usd: 1, month_usd: 0.25, over: null };
    const sent = stubApi({
      [DETAIL]: projectDetail({ assistant: on }),
      "PUT /api/admin/projects/p1/assistant": (b: unknown) => projectDetail({ assistant: { ...on, ...(b as object), over: "studio" } }),
    });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    const section = (await screen.findByText(/Потрачено за месяц/));
    expect(section).toHaveTextContent("$0.25 из $2.00");
    const save = screen.getByRole("button", { name: "Сохранить" });
    expect(save).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: "Отвечает заказчику сам" }));
    expect(sent.at(-1)).toMatchObject({ method: "PUT", body: { on: false, limit_usd: 2 } });
    expect(await screen.findByText(/Исчерпан лимит студии/)).toBeInTheDocument();
    await user.clear(screen.getByRole("spinbutton", { name: "Лимит в месяц, $" }));
    await user.click(save);
    expect(sent.at(-1)?.body).toEqual({ on: false, limit_usd: null });
    expect(await screen.findByText(/Потрачено за месяц/)).toHaveTextContent("из $1.00");
  });

  it("shows a load error and nothing else", async () => {
    stubApi({ [DETAIL]: fail(404, "нет такого проекта") });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("нет такого проекта");
  });

  it("removes a member after a confirmation and tells the list", async () => {
    const user = userEvent.setup();
    const onChanged = vi.fn();
    const sent = stubApi({
      [DETAIL]: projectDetail({ members: [projectMember({ user: ivan })] }),
      "DELETE /api/admin/projects/p1/members/u1": projectDetail(),
    });
    render(<ProjectView id="p1" onChanged={onChanged} />);
    expect(await screen.findByText("Участники (1)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Убрать" }));
    await user.click(screen.getByRole("button", { name: "Да" }));
    expect(await screen.findByText("Участники (0)")).toBeInTheDocument();
    expect(sent.at(-1)?.method).toBe("DELETE");
    expect(onChanged).toHaveBeenCalledOnce();
  });

  it("deletes the sources after a question that says it is irreversible, and shows how many went", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ [DETAIL]: projectDetail(), "DELETE /api/admin/projects/p1/sources": { deleted: 3 } });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Удалить исходники" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("переразобрать проект будет нельзя");
    await user.click(screen.getByRole("button", { name: "Да" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Удалено файлов: 3");
    expect(sent.at(-1)?.method).toBe("DELETE");
  });

  it("a «Мой ремонт» project shows its place in the queue", async () => {
    stubApi({ [DETAIL]: projectDetail({ intake_status: "needs_input", intake_reason: "Пришлите PDF", intake_since: "2026-12-05T10:00:00Z" }) });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    expect(await screen.findByText("нужны данные")).toBeInTheDocument();
    expect(screen.getByText("«Пришлите PDF»")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "в очереди" })).toHaveAttribute("href", "#/intake");
  });

  it("shows the refusal of a change next to the actions", async () => {
    const user = userEvent.setup();
    stubApi({
      [DETAIL]: projectDetail({ members: [projectMember({ user: ivan })] }),
      "DELETE /api/admin/projects/p1/members/u1": fail(409, "у проекта остаётся заказчик"),
    });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Убрать" }));
    await user.click(screen.getByRole("button", { name: "Да" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("у проекта остаётся заказчик");
  });

  it("adds a member picked from the database; the studio's own people are greyed out", async () => {
    const user = userEvent.setup();
    const inStudio = userRow({ id: "u5", name: "Сотрудник", space: { ...projectDetail().studio, kind: "studio", business: null, city: "", phone: "", folder: "", created: null } });
    const sent = stubApi({
      [DETAIL]: projectDetail(),
      "GET /api/admin/users?q=": [userRow({ id: "u4", name: "Заказчик" }), inStudio],
      "POST /api/admin/projects/p1/members": projectDetail({ members: [projectMember({ user: person({ id: "u4", name: "Заказчик" }) })] }),
    });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Добавить" }));
    const picker = screen.getByRole("dialog", { name: "Участник проекта nahirna-16" });
    expect(await within(picker).findByRole("button", { name: /Сотрудник.*в студии проекта/ })).toBeDisabled();
    await user.click(within(picker).getByRole("button", { name: /Заказчик/ }));
    await user.click(within(picker).getByRole("button", { name: "Добавить" }));
    expect(sent.at(-1)).toMatchObject({ method: "POST", body: { user: "u4", role: "client" } });
    expect(await screen.findByText("Участники (1)")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows members' access terms, an expired one in red, and the one-project hint for a client", async () => {
    stubApi({
      [DETAIL]: projectDetail({
        members: [
          projectMember({ user: ivan, expires: "2020-01-01T10:00:00Z" }),
          projectMember({ user: person({ id: "u2", name: "Ольга" }), role: "installer", expires: "2999-03-05T10:00:00Z" }),
          projectMember({ user: person({ id: "u3", name: "Пётр" }), role: "installer" }),
        ],
      }),
    });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    expect(await screen.findByText("истёк")).toHaveClass(/danger/);
    expect(screen.getByText("до 05.03.2999")).not.toHaveClass(/danger/);
    expect(screen.getByText("бессрочно")).toBeInTheDocument();
    expect(screen.getByText(/истёкшим сроком занимает свой один проект/)).toBeInTheDocument();
  });

  it("an invite shows the member's term apart from the link's own expiry", async () => {
    stubApi({
      [DETAIL]: projectDetail({
        invites: [invite({ id: "i1", access_days: 30, expires: "2026-12-05T10:00:00Z" }), invite({ id: "i2" })],
      }),
    });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    expect(await screen.findByText("доступ 30 дн.")).toBeInTheDocument();
    expect(screen.getByText("бессрочно")).toBeInTheDocument();
    expect(screen.getByText("до 05.12.2026")).toBeInTheDocument();
    expect(screen.queryByText(/истёкшим сроком/)).toBeNull();
  });

  it("issues a code and shows it once", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ [DETAIL]: projectDetail(), "POST /api/admin/projects/p1/codes": { code: "K7Q-2MX" } });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Выдать" }));
    const form = screen.getByRole("dialog", { name: "Код доступа к проекту" });
    await user.click(within(form).getByRole("button", { name: "заказчик" }));
    await user.type(within(form).getByPlaceholderText("Кому (подпись в списке)"), "Иван");
    await user.click(within(form).getByRole("button", { name: "Выдать" }));
    expect(sent.find((r) => r.method === "POST")?.body).toEqual({ role: "client_code", label: "Иван", days: 30 });
    expect(await screen.findByRole("dialog", { name: "Код доступа" })).toHaveTextContent("K7Q-2MX");
  });

  it("revokes an active code and an active invite; others have no button", async () => {
    const user = userEvent.setup();
    const sent = stubApi({
      [DETAIL]: projectDetail({
        codes: [
          { id: "c1", label: "Иван", role: "viewer", state: "active", code: "ABCD-2345", uses: 2, created: null, expires: null, last_used: null },
          { id: "c2", label: "", role: "viewer", state: "expired", uses: 0, created: null, expires: null, last_used: null },
        ],
        invites: [invite({ id: "i1" }), invite({ id: "i2", state: "accepted", accepted_by: ivan })],
      }),
      "DELETE /api/admin/projects/p1/codes/c1": projectDetail(),
      "DELETE /api/admin/invites/i1": { ok: true },
    });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    expect(await screen.findByText("принял Иван")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Отозвать" })).toHaveLength(2);
    const [code, link] = screen.getAllByRole("button", { name: "Отозвать" });
    await user.click(link);
    // the question floats over the table: the button stays, the rows keep their cells
    expect(screen.getByRole("dialog", { name: "Отозвать ссылку?" })).toHaveTextContent("Отозвать ссылку?");
    expect(link).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByRole("button", { name: "Отозвать" })).toHaveLength(2);
    await user.click(screen.getByRole("button", { name: "Да" }));
    expect(sent.some((r) => r.method === "DELETE" && r.path === "/api/admin/invites/i1")).toBe(true);
    await user.click(code);
    await user.click(screen.getByRole("button", { name: "Да" }));
    expect(await screen.findByText("Кодов нет")).toBeInTheDocument();
  });

  it("copies an active code from the list; an old code without a value shows a dash", async () => {
    const user = userEvent.setup();
    stubApi({
      [DETAIL]: projectDetail({
        codes: [
          { id: "c1", label: "Иван", role: "viewer", state: "active", code: "ABCD-2345", uses: 0, created: null, expires: null, last_used: null },
          { id: "c2", label: "Пётр", role: "viewer", state: "active", code: null, uses: 0, created: null, expires: null, last_used: null },
        ],
      }),
    });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    expect(await screen.findByText("ABCD-2345")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Скопировать/ })).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Скопировать код ABCD-2345" }));
    expect(await screen.findByRole("button", { name: "Скопировано" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Скопировано");
    expect(await navigator.clipboard.readText()).toBe("ABCD-2345");
  });

  it("opens support access for 72 hours with a reason and can take it back", async () => {
    const user = userEvent.setup();
    const granted = projectDetail({ support: [{ user: ivan, reason: "лист пустой", state: "active", expires: null }] });
    const sent = stubApi({
      [DETAIL]: projectDetail(),
      "GET /api/admin/users?q=": [userRow({ id: "u1", name: "Иван" })],
      "POST /api/admin/projects/p1/support": granted,
      "DELETE /api/admin/projects/p1/support/u1": projectDetail(),
    });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Открыть доступ" }));
    await user.click(await screen.findByRole("button", { name: /Иван/ }));
    await user.type(screen.getByRole("textbox", { name: "Причина" }), "лист пустой");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Добавить" }));
    expect(sent.at(-1)?.body).toEqual({ user: "u1", reason: "лист пустой", hours: 72 });
    expect(await screen.findByText("«лист пустой»")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Снять доступ" }));
    await user.click(screen.getByRole("button", { name: "Да" }));
    expect(await screen.findByText("Доступа поддержки нет")).toBeInTheDocument();
  });

  it("issues an invite link and reloads the project", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ [DETAIL]: projectDetail(), "POST /api/admin/projects/p1/invites": { url: "https://shtroba.app/i/xyz" } });
    render(<ProjectView id="p1" onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Ссылка" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Выдать" }));
    expect(sent.find((r) => r.method === "POST")?.body).toEqual({ role: "client", email: null, days: 7 });
    expect(await screen.findByRole("dialog", { name: "Ссылка-приглашение" })).toHaveTextContent("https://shtroba.app/i/xyz");
    expect(sent.filter((r) => r.path === "/api/admin/projects/p1")).toHaveLength(2);
  });
});
