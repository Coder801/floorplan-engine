import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { FILE_MAX } from "@/shared/intake";
import { summary } from "@/shared/testData";
import { UploadAborted, UploadError, type UploadOptions } from "@/shared/upload";
import { IntakeUpload } from "./index";

const pdf = (name = "plan.pdf", size = 2 * 1024 * 1024) => {
  const f = new File(["%PDF"], name, { type: "application/pdf" });
  Object.defineProperty(f, "size", { value: size });
  return f;
};
const picker = (c: HTMLElement) => c.querySelector<HTMLInputElement>("input[type=file]")!;
const sendButton = () => screen.getByRole("button", { name: "Отправить" });

describe("IntakeUpload", () => {
  it("Send is off until there is a name, a file and the consent", async () => {
    const user = userEvent.setup();
    const { container } = render(<IntakeUpload onDone={vi.fn()} send={vi.fn()} />);
    expect(sendButton()).toBeDisabled();
    await user.type(screen.getByRole("textbox", { name: "Название проекта" }), "Квартира");
    expect(sendButton()).toBeDisabled();
    await user.upload(picker(container), pdf());
    expect(sendButton()).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /Я загружаю дизайн-проект/ }));
    expect(sendButton()).toBeEnabled();
    // the address hint, the personal data hint, what we parse, the policy link
    expect(screen.getByText(/Адрес писать не нужно/)).toBeInTheDocument();
    expect(screen.getByText(/уберите из файлов ФИО, телефон и адрес/)).toBeInTheDocument();
    expect(screen.getByText(/DWG и DXF не разбираем/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Политика конфиденциальности" })).toHaveAttribute("href", "/privacy");
  });

  it("lists the files with sizes; a wrong type and a big file are refused by name; × removes one", async () => {
    const user = userEvent.setup({ applyAccept: false });
    const { container } = render(<IntakeUpload onDone={vi.fn()} send={vi.fn()} />);
    await user.upload(picker(container), [pdf("plan.pdf", 12.3 * 1024 * 1024), pdf("photo.jpg"), pdf("plan.dwg"), pdf("huge.pdf", FILE_MAX + 1)]);
    expect(screen.getByText("plan.pdf")).toBeInTheDocument();
    expect(screen.getByText("12,3 МБ")).toBeInTheDocument();
    expect(screen.getByText("photo.jpg")).toBeInTheDocument();
    expect(screen.getByText("plan.dwg: подходят PDF, JPG или PNG")).toBeInTheDocument();
    expect(screen.getByText("huge.pdf: файл больше 100 МБ")).toBeInTheDocument();
    expect(screen.getByText("Файлов: 2 из 20")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Убрать photo.jpg" }));
    expect(screen.queryByText("photo.jpg")).not.toBeInTheDocument();
    expect(screen.queryByText(/plan.dwg:/)).not.toBeInTheDocument();
  });

  it("sends the name and files, shows the progress and gives the card back", async () => {
    const user = userEvent.setup();
    const card = summary({ id: "new", intake_status: "queued" });
    let finish: (c: typeof card) => void = () => {};
    let opts: UploadOptions = {};
    const send = vi.fn((_b: { name: string; files: File[] }, o: UploadOptions) => {
      opts = o;
      return new Promise<typeof card>((r) => { finish = r; });
    });
    const onDone = vi.fn();
    render(<IntakeUpload onDone={onDone} send={send} initial={{ name: "  Кухня ", files: [pdf()], consent: true }} />);
    await user.click(sendButton());
    expect(send).toHaveBeenCalledWith({ name: "Кухня", files: [expect.any(File)] }, expect.anything());
    expect(screen.getByRole("progressbar", { name: "Загрузка файлов" })).toHaveAttribute("aria-valuenow", "0");
    expect(screen.getByRole("textbox", { name: "Название проекта" })).toBeDisabled();
    opts.onProgress?.(0.4);
    expect(await screen.findByText("Загружаем файлы… 40 %")).toBeInTheDocument();
    opts.onProgress?.(1);
    expect(await screen.findByText("Файлы загружены, сохраняем…")).toBeInTheDocument();
    finish(card);
    await waitFor(() => expect(onDone).toHaveBeenCalledWith(card));
  });

  it("Cancel aborts the upload and brings the form back without an error", async () => {
    const user = userEvent.setup();
    const send = vi.fn((_b: unknown, o: UploadOptions) => new Promise<never>((_r, reject) => {
      o.signal?.addEventListener("abort", () => reject(new UploadAborted()));
    }));
    render(<IntakeUpload onDone={vi.fn()} send={send} initial={{ name: "Кухня", files: [pdf()], consent: true }} />);
    await user.click(sendButton());
    await user.click(screen.getByRole("button", { name: "Отменить" }));
    expect(await screen.findByRole("button", { name: "Отправить" })).toBeEnabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows the server's detail; without one, the refusal in words", async () => {
    const user = userEvent.setup();
    const send = vi.fn()
      .mockRejectedValueOnce(new UploadError(413, "plan.pdf: файл больше 100 МБ"))
      .mockRejectedValueOnce(new UploadError(409, ""));
    render(<IntakeUpload onDone={vi.fn()} send={send} initial={{ name: "Кухня", files: [pdf()], consent: true }} />);
    await user.click(sendButton());
    expect(await screen.findByRole("alert")).toHaveTextContent("plan.pdf: файл больше 100 МБ");
    await user.click(sendButton());
    expect(await screen.findByRole("alert")).toHaveTextContent("В «Моём ремонте» уже есть проект.");
  });

  it("more files for a waiting project: no name, its own button", async () => {
    const user = userEvent.setup();
    const send = vi.fn().mockResolvedValue(summary());
    const { container } = render(<IntakeUpload project="p1" onDone={vi.fn()} send={send} />);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    await user.upload(picker(container), pdf());
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Отправить файлы" }));
    expect(send).toHaveBeenCalledWith({ name: "", files: [expect.any(File)] }, expect.anything());
  });
});
