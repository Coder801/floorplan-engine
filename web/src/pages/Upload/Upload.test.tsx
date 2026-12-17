import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { GUEST_TOTAL_MAX, isUploadPath, totalOk } from "@/shared/intake";
import { stubApi } from "@/shared/testApi";
import { me } from "@/shared/testData";
import { Upload } from "./index";

const create = vi.hoisted(() => vi.fn());
vi.mock("@/shared/api", async (original) => ({ ...(await original<object>()), createGuestProject: create }));

const guest = { auth: true, user: null, upload: true };
const pdf = new File(["%PDF"], "plan.pdf", { type: "application/pdf" });

describe("Upload", () => {
  it("takes a project without an account and shows its code", async () => {
    stubApi({ "GET /api/auth/me": guest });
    create.mockResolvedValue({ project: "mr-1", code: "K7Q2-MXAB", email: "ann@example.com", mailed: true });
    const user = userEvent.setup();
    render(<Upload />);
    await user.type(await screen.findByRole("textbox", { name: /Название проекта/ }), "Кухня");
    await user.upload(screen.getByLabelText("Выбрать файлы", { selector: "input" }), pdf);
    await user.click(screen.getByRole("checkbox"));
    const send = screen.getByRole("button", { name: "Отправить" });
    const email = screen.getByRole("textbox", { name: /Почта/ });
    expect(send).toBeDisabled();                  // the e-mail is required
    await user.type(email, "ann@example");
    expect(send).toBeDisabled();
    await user.type(email, ".com");
    await user.click(send);
    expect(await screen.findByText("K7Q2-MXAB")).toBeInTheDocument();
    expect(create.mock.lastCall?.slice(0, 3)).toEqual(["Кухня", "ann@example.com", [pdf]]);
    expect(screen.getByText(/Код отправили и на ann@example.com/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Скопировать код" }));
    expect(await navigator.clipboard.readText()).toBe("K7Q2-MXAB");
    expect(await screen.findByRole("button", { name: "Скопировано" })).toBeInTheDocument();
  });

  it("promises no letter when the server sends none", () => {
    stubApi({ "GET /api/auth/me": guest });
    render(<Upload initial={{ project: "mr-1", code: "K7Q2-MXAB", email: "ann@example.com", mailed: false }} />);
    expect(screen.queryByText(/ann@example.com/)).toBeNull();
    expect(screen.getByText(/Статус виден по коду/)).toBeInTheDocument();
  });

  it("with an account points to the main page; with uploads off says so", async () => {
    stubApi({ "GET /api/auth/me": { ...me(), upload: true } });
    const { unmount } = render(<Upload />);
    expect(await screen.findByRole("link", { name: "На главную" })).toHaveAttribute("href", "/");
    expect(screen.queryByRole("button", { name: "Отправить" })).toBeNull();
    unmount();
    stubApi({ "GET /api/auth/me": { auth: false } });
    render(<Upload />);
    expect(await screen.findByText("Загрузка проектов на этом сервере выключена.")).toBeInTheDocument();
  });

  it("knows its path and the limit of all files together", () => {
    expect([isUploadPath("/upload"), isUploadPath("/upload/"), isUploadPath("/"), isUploadPath("/uploads")]).toEqual([true, true, false, false]);
    expect(totalOk([{ size: GUEST_TOTAL_MAX }])).toBe(true);
    expect(totalOk([{ size: GUEST_TOTAL_MAX }, { size: 1 }])).toBe(false);
  });
});
