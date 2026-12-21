import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { fail, stubApi } from "@/shared/testApi";
import type { CatalogPage } from "@/shared/types";
import { ProductCatalog } from "./index";

const page = (over: Partial<CatalogPage> = {}): CatalogPage => ({
  core: false, editable: true,
  rows: [
    { key: "cable.3x2.5", names: { ru: "Кабель ВВГнг 3×2,5", uk: "Кабель ВВГнг 3×2,5" }, unit: "м", own: { title: "ВВГнг-LS 3×2,5", brand: "Одескабель", pack_qty: 100, reserve: 0.1 }, base: { title: "ВВГ 3×2,5", reserve: null } },
    { key: "socket_box", unit: "шт", own: null, base: { title: "Подрозетник", brand: "Hager", reserve: 0.05 } },
  ],
  ...over,
});

describe("ProductCatalog", () => {
  it("shows own and inherited products; edits are saved at once", async () => {
    const sent = stubApi({ "GET /api/catalog": page(), "POST /api/catalog": page() });
    render(<ProductCatalog />);
    const box = (await screen.findByText("socket_box · шт")).closest("tr")!;
    expect(screen.getByText("Кабель ВВГнг 3×2,5")).toBeInTheDocument();  // the server's name
    expect(within(box).getAllByText(/socket_box/)[0]).toBeInTheDocument();  // no name — the key
    expect(box).toHaveTextContent("как в каталоге Shtroba");
    await userEvent.click(within(box).getByRole("button", { name: "Изменить" }));
    expect(screen.getByLabelText("Название")).toHaveAttribute("placeholder", "Подрозетник");
    await userEvent.type(screen.getByLabelText("Артикул"), "A-1");
    const cable = screen.getByText("cable.3x2.5 · м").closest("tr")!;
    await userEvent.click(within(cable).getByRole("button", { name: "Сбросить" }));
    await userEvent.click(screen.getByRole("button", { name: "Сохранить каталог" }));
    expect(sent.find((s) => s.method === "POST")?.body).toEqual({ items: { socket_box: { article: "A-1", reserve: null }, "cable.3x2.5": null } });
    expect(await screen.findByText("Сохранено")).toBeInTheDocument();
  });

  it("a refusal names the field; read-only without the right", async () => {
    stubApi({ "GET /api/catalog": page(), "GET /api/prices": fail(403, "нет"), "POST /api/catalog": fail(422, "items.foo: нет такого материала в смете") });
    const { unmount } = render(<ProductCatalog />);
    await userEvent.type(await screen.findByLabelText("Ключ материала"), "foo");
    await userEvent.click(screen.getByRole("button", { name: "Добавить" }));
    await userEvent.click(screen.getByRole("button", { name: "Сохранить каталог" }));
    expect(await screen.findByText(/items\.foo: нет такого материала в смете/)).toBeInTheDocument();
    unmount();
    stubApi({ "GET /api/catalog": page({ editable: false }), "GET /api/prices": fail(403, "нет") });
    render(<ProductCatalog />);
    expect(await screen.findByText("Каталог правят владелец и проектировщик студии.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Изменить" })).toBeNull();
  });
});
