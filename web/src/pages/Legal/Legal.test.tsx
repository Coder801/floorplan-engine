import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import i18n, { setLanguage } from "@/shared/i18n";
import { Legal } from "./index";

afterEach(() => setLanguage("ru"));

describe("Legal", () => {
  it("the privacy policy: the draft note first, what we store, files, deletion, who sees it", () => {
    render(<Legal doc="privacy" />);
    expect(screen.getByRole("note")).toHaveTextContent("Черновик");
    expect(screen.getByRole("heading", { level: 1, name: "Политика конфиденциальности" })).toBeInTheDocument();
    for (const name of ["Что мы храним о вас", "Ваши файлы", "Как удалить", "Кто видит ваш проект"]) {
      expect(screen.getByRole("heading", { level: 2, name })).toBeInTheDocument();
    }
    expect(screen.getByText(/только для входа и писем о проекте/)).toBeInTheDocument();
    expect(screen.getByText(/третьим лицам не передаём/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Условия использования" })).toHaveAttribute("href", "/terms");
    expect(document.title).toMatch(/^Политика конфиденциальности — Shtroba/);
  });

  it("the terms: free version, the time is a target, the drawing is for reference", () => {
    render(<Legal doc="terms" />);
    expect(screen.getByRole("note")).toHaveTextContent("Черновик");
    expect(screen.getByRole("heading", { level: 2, name: "Бесплатная версия" })).toBeInTheDocument();
    expect(screen.getByText(/Это ориентир, а не гарантия/)).toBeInTheDocument();
    expect(screen.getByText(/под ответственность исполнителя работ/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Политика конфиденциальности" })).toHaveAttribute("href", "/privacy");
  });

  it("switches the language on the page", async () => {
    render(<Legal doc="terms" />);
    await userEvent.click(within(screen.getByRole("radiogroup", { name: "Язык" })).getByRole("radio", { name: "EN" }));
    expect(i18n.language).toBe("en");
    expect(await screen.findByRole("heading", { level: 1, name: "Terms of use" })).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("Draft");
  });
});
