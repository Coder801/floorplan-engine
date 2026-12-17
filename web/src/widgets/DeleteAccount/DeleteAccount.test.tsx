import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { fail, stubApi } from "@/shared/testApi";
import { DeleteAccount } from "./index";

function show(over: Partial<Parameters<typeof DeleteAccount>[0]> = {}) {
  const props = { email: "ivan@example.com", phone: null, onClose: vi.fn(), onDeleted: vi.fn(), ...over };
  render(<DeleteAccount {...props} />);
  return props;
}

describe("DeleteAccount", () => {
  it("asks for the e-mail; without one — for the phone", () => {
    const { unmount } = render(<DeleteAccount email={null} phone="+380501234567" onClose={vi.fn()} onDeleted={vi.fn()} />);
    expect(screen.getByRole("textbox", { name: "Чтобы подтвердить, введите свой номер телефона: +380501234567" })).toHaveFocus();
    unmount();
    show();
    expect(screen.getByRole("textbox", { name: "Чтобы подтвердить, введите свою почту: ivan@example.com" })).toBeInTheDocument();
  });

  it("«Delete for good» is on only when the text matches", async () => {
    const user = userEvent.setup();
    show();
    const go = screen.getByRole("button", { name: "Удалить навсегда" });
    await user.type(screen.getByRole("textbox"), "ivan@example");
    expect(go).toBeDisabled();
    await user.type(screen.getByRole("textbox"), ".com");
    expect(go).toBeEnabled();
  });

  it("a 422 says the text does not match; a 409 shows the server's reason", async () => {
    const user = userEvent.setup();
    stubApi({ "DELETE /api/auth/me": fail(422, "не совпадает") });
    const props = show();
    await user.type(screen.getByRole("textbox"), "ivan@example.com");
    await user.click(screen.getByRole("button", { name: "Удалить навсегда" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Не совпадает с почтой или телефоном аккаунта.");
    stubApi({ "DELETE /api/auth/me": fail(409, "Сначала передайте фирму: в ней есть сотрудники и проекты") });
    await user.click(screen.getByRole("button", { name: "Удалить навсегда" }));
    expect(await screen.findByText("Сначала передайте фирму: в ней есть сотрудники и проекты")).toBeInTheDocument();
    expect(props.onDeleted).not.toHaveBeenCalled();
  });

  it("Cancel closes it", async () => {
    const props = show();
    await userEvent.click(screen.getByRole("button", { name: "Отмена" }));
    expect(props.onClose).toHaveBeenCalledOnce();
  });
});
