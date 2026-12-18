// The interface while prices are off (shared/prices.ts): no price, sum or "estimate" in any screen
// that shows them otherwise, the quantities stay. The other tests run with prices on (testSetup.ts)
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PriceList } from "@/widgets/PriceList";
import { EstimateStage } from "@/widgets/EstimateStage";
import { OverviewStage } from "@/widgets/OverviewStage";
import { SidePanel } from "@/widgets/SidePanel";
import { Wizard } from "@/widgets/Wizard";
import { WorkBoard } from "@/widgets/WorkBoard";
import { WorkCard } from "@/widgets/WorkCard";
import { WorkList } from "@/widgets/WorkList";
import { WorkPlanActions } from "@/widgets/WorkPlanActions";
import { CLIENT, STUDIO, draftState, workState } from "@/widgets/WorkStage/mock";
import { WorkSummary } from "@/widgets/WorkSummary";
import i18n, { setPrices } from "@/shared/i18n";
import { en } from "@/shared/i18n/en";
import { ru } from "@/shared/i18n/ru";
import { uk } from "@/shared/i18n/uk";
import { shownEstimate } from "@/shared/prices";
import { stubApi } from "@/shared/testApi";
import { overview, pricePage, project, variants } from "@/shared/testData";
import type { SideTable } from "@/shared/types";

const MONEY = /грн|₴|цен[аыуе]|смет|сумм|опла[тч]|прайс/i;
const noMoney = () => expect(document.body.textContent).not.toMatch(MONEY);
const work = { run: vi.fn(async () => true), busy: false, open: null, onOpen: vi.fn() };

// A build made while prices were shown
const table: SideTable = {
  title: "Смета электрики", columns: ["№", "Позиция", "Ед.", "Кол.", "Цена", "Сумма"],
  align: ["left", "left", "center", "right", "right", "right"],
  rows: [
    { cells: ["", "Работы", "", "", "", ""], section: true },
    { cells: ["1", "Штроба", "м", "60", "168", "10 080"], hint: "по трассам",
      scope: { includes: ["разметка"], result: "штроба под кабель" } },
    { cells: ["2", "Подрозетник", "шт", "24", "—", "—"], hint: "Цена уточняется" },
    { cells: ["", "Итого", "", "", "", "10 080"] },
  ],
  total: ["", "Итого", "", "", "", "10 080"],
  notes: ["Цены: прайс студии", "Без цены: 1 поз.", "Длина кабеля — с запасом"],
};

beforeEach(() => setPrices(false));

describe("prices off", () => {
  it("a priced build becomes a bill of quantities; with prices on it is left as is", () => {
    const shown = shownEstimate(table);
    expect(shown.title).toBe("Ведомость объёмов электрики");
    expect(shown.columns).toEqual(["№", "Позиция", "Ед.", "Кол."]);
    expect(shown.rows.map((r) => r.cells)).toEqual([["", "Работы", "", ""], ["1", "Штроба", "м", "60"], ["2", "Подрозетник", "шт", "24"]]);
    expect(shown.rows.map((r) => r.hint)).toEqual([undefined, "по трассам", undefined]);
    expect(shown.total).toBeUndefined();
    expect(shown.notes).toEqual(["Длина кабеля — с запасом"]);
    setPrices(true);
    expect(shownEstimate(table)).toBe(table);
  });

  it("no string of the interface names a price or an estimate, but for the parts that are hidden", () => {
    // Shown only with prices on, or about the price list itself
    const hidden = /^(prices\.|overview\.(col|total|openEstimate|plumbingEstimate|unpriced)|wizard\.(noPrices|done\.total$)|work\.(unpriced|paid|summary\.|card\.)|studio\.sections\.plumbing)/;
    const words = { ru: /цен[аыуе]([^а-я]|$)|смет|прайс/i, uk: /цін[аиу]([^а-яі]|$)|кошторис|прайс/i, en: /\bprices?\b|\bestimates?\b/i };
    const leaves = (v: unknown, path: string): string[] =>
      (typeof v === "string" ? [path] : Object.entries(v as object).flatMap(([k, x]) => leaves(x, path ? `${path}.${k}` : k)));
    expect(i18n.getResource("ru", "translation", "estimate.tab")).toBe("Объём работ");
    for (const [code, all] of Object.entries({ ru, uk, en }) as [keyof typeof words, unknown][]) {
      const found = leaves(all, "").filter((k) => !hidden.test(k)
        && words[code].test(String(i18n.getResource(code, "translation", k) ?? "")));
      expect(found, code).toEqual([]);
    }
  });

  it("the scope of work tab and its side panel: quantities, no totals", async () => {
    render(<><EstimateStage items={[{ table, xlsx: "/e.xlsx", report: "p1", kind: "electrical" }]} />
      <SidePanel tab="tables" onTab={vi.fn()} page={null} drawing={null} wall={null} estimate={table} /></>);
    expect(screen.getByRole("row", { name: /Штроба/ })).toHaveTextContent("60");
    expect(screen.getByText("Позиций")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Штроба" }));
    expect(screen.getByRole("heading", { name: "Входит в работу" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Excel электрики" }));
    expect(screen.getByRole("dialog", { name: "Объём работ в Excel" })).toBeInTheDocument();
    noMoney();
  });

  it("the overview compares metres and devices and has no total", () => {
    const vs = variants();
    render(<OverviewStage overview={overview()} variants={vs} project={project()} openQuestions={0} canChoose onEstimate={vi.fn()} onDrawer={vi.fn()} onWizard={vi.fn()} />);
    expect(screen.getByRole("columnheader", { name: "Кабель, м" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Ваш набор/ })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Итог по проекту/ })).toBeNull();
    noMoney();
  });

  it("the wizard shows metres on the cards and no price", () => {
    render(<Wizard project={project()} variants={variants()} ceiling={null} reserve={null} onApply={vi.fn()} onClose={vi.fn()} onQuestions={vi.fn()} />);
    expect(screen.getAllByText(/м кабеля/).length).toBeGreaterThan(0);
    noMoney();
  });

  it("tasks: the board, the client's list and the summary without sums", () => {
    render(<><WorkBoard state={workState({ can: STUDIO })} {...work} /><WorkList state={workState({ can: CLIENT })} {...work} />
      <WorkSummary state={workState()} /></>);
    expect(screen.getAllByText("1 из 7").length).toBeGreaterThan(0);
    noMoney();
  });

  it("the task card: plan and fact of the lines, an own line without a price", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ "POST /api/projects/p1/work/tasks/cable/lines": workState() });
    const state = draftState("draft");
    const task = { ...state.tasks.find((t) => t.id === "cable")!, money_editable: true };
    render(<WorkCard task={task} state={state} run={async (call) => { await call("p1"); return true; }} busy={false} error={null}
                     onError={vi.fn()} me={null} onClose={vi.fn()} />);
    await user.click(screen.getByRole("tab", { name: /Позиции/ }));
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent).filter(Boolean)).toEqual(["Позиция", "План", "Факт"]);
    await user.click(screen.getByRole("button", { name: /Добавить строку/ }));
    await user.type(screen.getByRole("textbox", { name: "Название" }), "Скоба");
    await user.click(screen.getByRole("button", { name: "Добавить" }));
    expect(sent.at(-1)?.body).toMatchObject({ title: "Скоба", qty: 1, price: null });
    noMoney();
  });

  it("approving a plan names no sum", async () => {
    const ask = vi.fn(() => false);
    vi.stubGlobal("confirm", ask);
    render(<WorkPlanActions state={{ ...draftState("proposed"), can: CLIENT }} {...work} />);
    await userEvent.click(screen.getByRole("button", { name: "Утвердить план" }));
    expect(ask).toHaveBeenCalledWith(expect.not.stringMatching(MONEY));
  });

  it("the studio keeps the joints, saved without prices", async () => {
    const sent = stubApi({ "GET /api/prices": pricePage(), "POST /api/prices": pricePage({ splice: "crimp" }) });
    render(<PriceList />);
    const choice = await screen.findByRole("radiogroup", { name: "Соединения в подрозетниках выключателей" }).catch(() => screen.getByRole("group", { name: "Соединения в подрозетниках выключателей" }));
    expect(screen.queryByRole("table")).toBeNull();
    await userEvent.click(within(choice).getByText("Опрессовка"));
    await userEvent.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(sent.at(-1)?.body).toMatchObject({ splice: "crimp" });
    noMoney();
  });
});
