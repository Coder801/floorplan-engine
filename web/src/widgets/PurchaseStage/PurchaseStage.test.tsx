import { act, render, renderHook, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { fail, stubApi } from "@/shared/testApi";
import { control, purchaseState } from "./mock";
import { usePurchase } from "./usePurchase";
import { PurchaseStage } from "./index";

const rowOf = (name: string) => screen.getByRole("button", { name: new RegExp(name) }).closest("tr")!;

describe("PurchaseStage", () => {
  it("loading, no plan yet", () => {
    const { unmount } = render(<PurchaseStage projectKey="p1" control={control("studio", { state: null })} />);
    expect(screen.getByRole("status")).toHaveTextContent("Загрузка закупки…");
    unmount();
    render(<PurchaseStage projectKey="p1" control={control("studio", { state: purchaseState({ plan_state: null, rows: [], extra: [] }) })} />);
    expect(screen.getByText("Сначала создайте план работ на вкладке «Задачи»")).toBeInTheDocument();
  });

  it("shows packs, partly bought, the product link and the downloads", () => {
    render(<PurchaseStage projectKey="p1" control={control("studio")} />);
    const cable = rowOf("Кабель ВВГнг");
    expect(cable).toHaveTextContent("5 бухт · 500 м");
    expect(cable).toHaveTextContent("200 / 500");
    expect(cable).toHaveTextContent("частично");
    const link = within(cable).getByRole("link");
    expect(link).toHaveAttribute("href", "https://shop.example/cable");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("link", { name: "XLSX" })).toHaveAttribute("href", "/api/projects/p1/purchase.xlsx");
    expect(within(rowOf("Клипса")).getByRole("button", { name: "+ товар" })).toBeInTheDocument();
  });

  it("the client edits only its rows and downloads its list", async () => {
    render(<PurchaseStage projectKey="p1" control={control("client")} />);
    expect(screen.getByRole("link", { name: "CSV" })).toHaveAttribute("href", "/api/projects/p1/purchase.csv?buyer=client");
    expect(within(rowOf("Кабель ВВГнг")).queryByRole("button", { name: "+ товар" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Кабель ВВГнг/ }));
    expect(screen.queryByRole("button", { name: "Сохранить" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Клипса/ }));
    expect(screen.getByRole("button", { name: "Сохранить" })).toBeInTheDocument();
    expect(screen.queryByRole("radiogroup", { name: "Кто покупает" })).toBeNull();
    expect(screen.queryByLabelText("Запас, %")).toBeNull();
    expect(screen.getByRole("radio", { name: "На объекте" })).toBeDisabled();
  });

  it("the installer marks on site; a viewer only reads", async () => {
    const { unmount } = render(<PurchaseStage projectKey="p1" control={control("installer")} />);
    await userEvent.click(screen.getByRole("button", { name: /Кабель ВВГнг/ }));
    expect(screen.getByRole("radio", { name: "На объекте" })).toBeEnabled();
    expect(screen.getByRole("radio", { name: "Заказано" })).toBeDisabled();
    expect(screen.queryByLabelText("Название")).toBeNull();
    expect(screen.queryByRole("button", { name: "+ добавить" })).toBeNull();
    unmount();
    render(<PurchaseStage projectKey="p1" control={control(null)} />);
    await userEvent.click(screen.getByRole("button", { name: /Кабель ВВГнг/ }));
    expect(screen.queryByRole("button", { name: "Сохранить" })).toBeNull();
    expect(screen.queryByRole("radiogroup", { name: "Статус" })).toBeNull();
  });

  it("the studio saves only the changed fields and remembers a project product in the catalog", async () => {
    const run = vi.fn().mockResolvedValue(true);
    render(<PurchaseStage projectKey="p1" control={control("studio", { run })} />);
    await userEvent.click(screen.getByRole("button", { name: /Кабель ВВГнг/ }));
    expect(screen.queryByRole("button", { name: "Запомнить в каталоге студии" })).toBeNull();  // from the catalog already
    await userEvent.click(within(screen.getByRole("radiogroup", { name: "Кто покупает" })).getByRole("radio", { name: "Заказчик" }));
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    const sent = stubApi({ "PATCH /api/projects/p1/purchase/items/cable.3x2.5": {} });
    await run.mock.calls[0][0]("p1");
    expect(sent[0].body).toEqual({ buyer: "client" });
    await userEvent.click(screen.getByRole("button", { name: /Подрозетник/ }));
    expect(screen.getByRole("button", { name: "Запомнить в каталоге студии" })).toBeInTheDocument();
  });

  it("groups by task in the plan's order with each task's share", async () => {
    render(<PurchaseStage projectKey="p1" control={control("studio")} taskOrder={["t2", "t1"]} />);
    await userEvent.click(screen.getByRole("radio", { name: "По задачам" }));
    const groups = screen.getAllByRole("columnheader").filter((h) => h.getAttribute("scope") === "colgroup").map((h) => h.textContent);
    expect(groups).toEqual(["Кабель: свет", "Штробы и кабель: розетки"]);
    expect(screen.getAllByRole("button", { name: /Кабель ВВГнг/ })).toHaveLength(2);
  });

  it("filters by buyer and puts the client's rows first in the simple mode", async () => {
    const { unmount } = render(<PurchaseStage projectKey="p1" control={control("studio")} simple />);
    const names = () => screen.getAllByRole("button", { expanded: false }).map((b) => b.textContent);
    expect(names()[0]).toMatch(/Клипса/);
    unmount();
    render(<PurchaseStage projectKey="p1" control={control("studio")} />);
    await userEvent.click(screen.getByRole("radio", { name: "Заказчик" }));
    expect(screen.queryByRole("button", { name: /Кабель ВВГнг/ })).toBeNull();
    expect(screen.getByRole("link", { name: "XLSX" })).toHaveAttribute("href", "/api/projects/p1/purchase.xlsx?buyer=client");
  });

  it("adds an extra material", async () => {
    const run = vi.fn().mockResolvedValue(true);
    render(<PurchaseStage projectKey="p1" control={control("client", { run })} />);
    await userEvent.click(screen.getByRole("button", { name: "+ добавить" }));
    const form = screen.getByRole("button", { name: "Добавить" }).closest("form")!;
    await userEvent.type(within(form).getByLabelText("Название"), "Свёрла");
    await userEvent.type(within(form).getByLabelText("Количество"), "3");
    await userEvent.click(screen.getByRole("button", { name: "Добавить" }));
    const sent = stubApi({ "POST /api/projects/p1/purchase/extra": {} });
    await run.mock.calls[0][0]("p1");
    expect(sent[0].body).toEqual({ title: "Свёрла", qty: 3, unit: "" });
  });
});

describe("usePurchase", () => {
  it("loads when active, reads the list again after a write, keeps a refusal in words", async () => {
    const sent = stubApi({
      "GET /api/projects/p1/purchase": purchaseState(),
      "PATCH /api/projects/p1/purchase/items/cable.3x2.5": fail(403, "reserve: это поле правит студия"),
      "DELETE /api/projects/p1/purchase/extra/e1": { deleted: true },
    });
    const { result, rerender } = renderHook(({ active }) => usePurchase("p1", active), { initialProps: { active: false } });
    expect(sent).toHaveLength(0);
    rerender({ active: true });
    await vi.waitFor(() => expect(result.current.state?.rows).toHaveLength(3));
    let ok = true;
    const api = await import("@/shared/api");
    await act(async () => { ok = await result.current.run((k) => api.editPurchaseRow(k, "cable.3x2.5", { reserve: 0.2 })); });
    expect(ok).toBe(false);
    expect(result.current.error).toBe("reserve: это поле правит студия");
    await act(async () => { ok = await result.current.run((k) => api.deletePurchaseExtra(k, "e1")); });
    expect(ok).toBe(true);
    expect(result.current.error).toBeNull();
    expect(sent.map((s) => s.method)).toEqual(["GET", "PATCH", "DELETE", "GET"]);
  });
});
