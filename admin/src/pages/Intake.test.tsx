import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { fail, stubApi } from "@/shared/testApi";
import { intakeRow, projectDetail } from "@/shared/testData";
import { Intake, waitingCount } from "./Intake";

const LIST = "GET /api/admin/intake";
const row = (name: string) => screen.getByRole("link", { name }).closest("tr") as HTMLElement;

describe("Intake", () => {
  it("lists the queue oldest first: project, who, files, status, waiting — late in red", async () => {
    stubApi({
      [LIST]: [
        intakeRow({ id: "p1", name: "Старый", late: true, waiting_seconds: 2 * 86400 + 4 * 3600 }),
        intakeRow({ id: "p2", name: "Новый", intake_status: "needs_input", intake_reason: "Пришлите PDF", owner: { id: "u3", email: null, phone: "+380501234567", lang: "uk" } }),
      ],
    });
    render(<Intake version={0} onChanged={vi.fn()} />);
    const old = await screen.findByRole("link", { name: "Старый" });
    expect(old).toHaveAttribute("href", "#/projects/p1");
    expect(screen.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("link")[0].textContent)).toEqual(["Старый", "Новый"]);
    expect(within(row("Старый")).getByText("2 дн 4 ч !")).toHaveAttribute("title", "ждёт больше суток");
    expect(within(row("Старый")).getByRole("link", { name: "ira@example.com" })).toHaveAttribute("href", "#/users/u2");
    expect(within(row("Старый")).getByText("2")).toHaveAttribute("title", "plan.pdf\nkitchen.jpg");
    expect(within(row("Новый")).getByText("нужны данные")).toHaveAttribute("title", "Пришлите PDF");
    expect(within(row("Новый")).getByText("+380501234567")).toBeInTheDocument();
    expect(screen.getByText("2 в очереди, ждут нас 1")).toBeInTheDocument();
  });

  it("shows the contact e-mail of an upload without an account", async () => {
    stubApi({ [LIST]: [intakeRow({ owner: null, contact_email: "guest@example.com" })] });
    render(<Intake version={0} onChanged={vi.fn()} />);
    expect(await screen.findByText("guest@example.com · по коду")).toBeInTheDocument();
  });

  it("copies the pull command", async () => {
    const user = userEvent.setup();
    const write = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText: write }, configurable: true });
    stubApi({ [LIST]: [intakeRow()] });
    render(<Intake version={0} onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Скопировать команду pull" }));
    expect(write).toHaveBeenCalledWith("uv run floorplan-engine project pull mr-1a2b3c4d");
  });

  it("«In progress» only for a queued one; the change tells the section", async () => {
    const user = userEvent.setup();
    const onChanged = vi.fn();
    const sent = stubApi({
      [LIST]: [intakeRow(), intakeRow({ id: "p2", name: "Второй", intake_status: "in_progress" })],
      "PUT /api/admin/projects/p1/intake": projectDetail({ intake_status: "in_progress" }),
    });
    render(<Intake version={0} onChanged={onChanged} />);
    await screen.findByRole("link", { name: "Квартира" });
    expect(within(row("Второй")).queryByRole("button", { name: "В работу" })).toBeNull();
    await user.click(within(row("Квартира")).getByRole("button", { name: "В работу" }));
    expect(sent.at(-1)).toEqual({ method: "PUT", path: "/api/admin/projects/p1/intake", body: { status: "in_progress" } });
    expect(onChanged).toHaveBeenCalledOnce();
  });

  it("«Needs data» asks for the reason and sends it", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ [LIST]: [intakeRow()], "PUT /api/admin/projects/p1/intake": projectDetail() });
    render(<Intake version={0} onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Нужны данные" }));
    const dialog = screen.getByRole("dialog", { name: "Нужны данные: Квартира" });
    const send = within(dialog).getByRole("button", { name: "Отправить" });
    expect(send).toBeDisabled();
    await user.type(within(dialog).getByRole("textbox", { name: "Что прислать" }), "Пришлите чертёж в PDF");
    await user.click(send);
    expect(sent.at(-1)?.body).toEqual({ status: "needs_input", reason: "Пришлите чертёж в PDF" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("«Publish» asks first; a 409 without a build shows the server's reason", async () => {
    const user = userEvent.setup();
    const sent = stubApi({
      [LIST]: [intakeRow()],
      "PUT /api/admin/projects/p1/intake": fail(409, "нет модели — сначала разбор и project push"),
    });
    render(<Intake version={0} onChanged={vi.fn()} />);
    await user.click(await screen.findByRole("button", { name: "Опубликовать" }));
    await user.click(screen.getByRole("button", { name: "Да" }));
    expect(sent.at(-1)?.body).toEqual({ status: "ready" });
    expect(await screen.findByRole("alert")).toHaveTextContent("нет модели — сначала разбор и project push");
  });

  it("an empty queue says so; the count leaves out those waiting for the person", async () => {
    stubApi({ [LIST]: [] });
    render(<Intake version={0} onChanged={vi.fn()} />);
    expect(await screen.findByText("Очередь пуста")).toBeInTheDocument();
    expect(waitingCount([intakeRow(), intakeRow({ intake_status: "in_progress" }), intakeRow({ intake_status: "needs_input" })])).toBe(2);
  });
});
