import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { stubApi } from "@/shared/testApi";
import type { WorkRun } from "@/shared/work";
import { CLIENT, draftState, INSTALLER, workState } from "@/widgets/WorkStage/mock";
import { WorkBoard } from "./index";

// A run that sends the request to the stubbed API, like useWork does
const live = (): WorkRun => vi.fn(async (call) => { await call("p1"); return true; });

// jsdom has no DataTransfer: a stub with what the tile touches
const dataTransfer = () => ({ setData: vi.fn(), effectAllowed: "", dropEffect: "" });
const column = (name: string) => screen.getByRole("region", { name });
const tile = (col: string, name: RegExp) => within(column(col)).getByRole("button", { name });
const drag = (from: HTMLElement, to: HTMLElement) => {
  fireEvent.dragStart(from, { dataTransfer: dataTransfer() });
  fireEvent.dragOver(to, { dataTransfer: dataTransfer() });
};

describe("WorkBoard", () => {
  it("shows the approved plan and tasks by status; a tile opens its card", async () => {
    const onOpen = vi.fn();
    render(<WorkBoard state={workState()} run={live()} busy={false} open="cable" onOpen={onOpen} />);
    expect(screen.getByRole("heading", { level: 1, name: "Работы по плану" })).toBeInTheDocument();
    expect(screen.getByText("Утверждён")).toBeInTheDocument();
    expect(screen.getByText("Утверждён студией за заказчика — по звонку: звонок 2.11, Андрей")).toBeInTheDocument();
    // Progress without money: the sums are said once, in the side panel (WorkSummary)
    expect(screen.getByText("Принято 2 из 9")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Принято 2 из 9" })).toHaveAttribute("aria-valuenow", "2");
    expect(screen.queryByText(/Оплачено/)).toBeNull();
    const review = screen.getByRole("region", { name: "На приёмке" });
    expect(within(review).getByRole("button", { name: /Сверление и установка подрозетников/ })).toBeInTheDocument();
    const returned = screen.getByRole("region", { name: "Возвращено" });
    const cable = within(returned).getByRole("button", { name: /Прокладка кабеля/ });
    expect(cable).toHaveAttribute("aria-pressed", "true");
    expect(cable).toHaveTextContent("фото: 1");
    const todo = screen.getByRole("region", { name: "К работе" });
    expect(within(todo).getByText("ждёт: Прокладка кабеля, коробки и кабельные проходки, Соединения в коробках")).toBeInTheDocument();
    expect(within(todo).getAllByText("нужно фото").length).toBeGreaterThan(0);
    await userEvent.click(within(review).getByRole("button", { name: /Сверление и установка подрозетников/ }));
    expect(onOpen).toHaveBeenCalledWith("socket_boxes");
  });

  it("filters by domain and remembers the choice", async () => {
    const user = userEvent.setup();
    render(<WorkBoard state={workState()} run={live()} busy={false} open={null} onOpen={vi.fn()} />);
    await user.click(screen.getByRole("radio", { name: "Сантехника" }));
    expect(screen.queryByRole("button", { name: /Прокладка кабеля/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Водопровод/ })).toBeInTheDocument();
    expect(localStorage.getItem("work-domain")).toBe("plumbing");
  });

  it("adds a task after approval as extra work", async () => {
    const user = userEvent.setup();
    const sent = stubApi({ "POST /api/projects/p1/work/tasks": workState() });
    render(<WorkBoard state={workState()} run={live()} busy={false} open={null} onOpen={vi.fn()} />);
    await user.click(screen.getByRole("button", { name: "Добавить задачу" }));
    expect(screen.getByText(/задача пойдёт как доп. работа/)).toBeInTheDocument();
    const add = screen.getByRole("button", { name: "Добавить" });
    expect(add).toBeDisabled();
    await user.type(screen.getByRole("textbox", { name: "Название" }), "Ниша под роутер");
    await user.selectOptions(screen.getByRole("combobox", { name: "Раздел" }), "Другое");
    await user.selectOptions(screen.getByRole("combobox", { name: "Фото при сдаче" }), "обязательно");
    await user.click(add);
    expect(sent[0].body).toEqual({ title: "Ниша под роутер", description: "", domain: "other", photo: "required" });
    expect(screen.queryByRole("textbox", { name: "Название" })).toBeNull();
  });

  it("a draft is one column; the plan sum is in the side panel, the tiles keep theirs", () => {
    render(<WorkBoard state={draftState("draft")} run={live()} busy={false} open={null} onOpen={vi.fn()} />);
    expect(screen.getAllByRole("region")).toHaveLength(1);
    expect(screen.getByText(/Черновик из сметы/)).not.toHaveTextContent("Сумма");
    const tiles = screen.getAllByRole("region")[0].querySelectorAll("button").length;
    expect(screen.getAllByText(/^работа .+ · материалы /)).toHaveLength(tiles);
    expect(screen.getByRole("button", { name: "Отправить заказчику" })).toBeInTheDocument();
  });

  describe("drag and drop between the columns", () => {
    it("a plain transition is sent at once; the tile waits for the answer", async () => {
      const sent = stubApi({ "POST /api/projects/p1/work/tasks/water/status": workState() });
      render(<WorkBoard state={workState()} run={live()} busy={false} open={null} onOpen={vi.fn()} />);
      const water = tile("К работе", /Водопровод/);
      expect(water).toHaveAttribute("draggable", "true");
      drag(water, column("В работе"));
      expect(column("В работе")).toHaveAttribute("data-drop", "ok");
      expect(column("В работе")).toHaveAttribute("data-over");
      expect(column("На приёмке")).not.toHaveAttribute("data-drop");
      expect(water).toHaveClass(/dragging/);
      fireEvent.drop(column("В работе"));
      expect(water).toHaveAttribute("aria-busy", "true");
      expect(sent).toEqual([{ method: "POST", path: "/api/projects/p1/work/tasks/water/status", body: { to: "in_progress" } }]);
      await vi.waitFor(() => expect(water).not.toHaveAttribute("aria-busy"));
    });

    it("a transition with a comment or for the client opens the card with the intent", () => {
      const sent = stubApi({});
      const onOpen = vi.fn();
      render(<WorkBoard state={workState()} run={live()} busy={false} open={null} onOpen={onOpen} />);
      drag(tile("На приёмке", /Сверление и установка подрозетников/), column("Возвращено"));
      expect(column("Возвращено")).toHaveAttribute("data-drop", "card");
      expect(column("Принято")).toHaveAttribute("data-drop", "card");   // the studio accepts for the client
      fireEvent.drop(column("Возвращено"));
      expect(onOpen).toHaveBeenCalledWith("socket_boxes", "returned");
      expect(sent).toHaveLength(0);
    });

    it("a blocked column is a warning target: the drop opens the card, nothing is sent", () => {
      const sent = stubApi({});
      const onOpen = vi.fn();
      render(<WorkBoard state={workState({ can: INSTALLER, assignees: [] })} run={live()} busy={false} open={null} onOpen={onOpen} />);
      const insulation = tile("К работе", /Замер изоляции/);   // waits for other tasks: the installer cannot start it
      drag(insulation, column("В работе"));
      expect(column("В работе")).toHaveAttribute("data-drop", "blocked");
      fireEvent.drop(column("В работе"));
      expect(onOpen).toHaveBeenCalledWith("insulation", "in_progress");
      expect(sent).toHaveLength(0);
    });

    it("a column no button leads to takes nothing; a tile without a transition is not draggable", () => {
      const sent = stubApi({});
      const onOpen = vi.fn();
      render(<WorkBoard state={workState({ can: INSTALLER, assignees: [] })} run={live()} busy={false} open={null} onOpen={onOpen} />);
      drag(tile("К работе", /Водопровод/), column("Принято"));
      expect(column("Принято")).not.toHaveAttribute("data-drop");
      fireEvent.drop(column("Принято"));
      expect(onOpen).not.toHaveBeenCalled();
      expect(sent).toHaveLength(0);
      expect(tile("На приёмке", /Сверление и установка подрозетников/)).toHaveAttribute("draggable", "false");   // the installer does not accept
      expect(tile("Принято", /Штробы/)).toHaveAttribute("draggable", "false");
    });

    it("a plan not approved yet has one column: nothing drags", () => {
      render(<WorkBoard state={draftState("draft")} run={live()} busy={false} open={null} onOpen={vi.fn()} />);
      for (const b of within(column("Предложено")).getAllByRole("button")) expect(b).toHaveAttribute("draggable", "false");
    });
  });

  it("warns when the model changed after the plan", () => {
    render(<WorkBoard state={workState({ model_version: 5 })} run={live()} busy={false} open={null} onOpen={vi.fn()} />);
    expect(screen.getByText(/Модель менялась после плана \(версия 3 → 5\)/)).toBeInTheDocument();
  });

  describe("the client: the same board, nothing moves", () => {
    it("shows the columns and what the client is asked; tiles open the card and do not drag", async () => {
      const onOpen = vi.fn();
      render(<WorkBoard state={workState({ can: CLIENT, assignees: [] })} run={live()} busy={false} open={null} onOpen={onOpen} />);
      expect(screen.getByText("Принято 2 из 9")).toBeInTheDocument();
      const boxes = tile("На приёмке", /Сверление и установка подрозетников/);
      expect(boxes).toHaveTextContent("Примите работу");
      expect(boxes).toHaveClass(/asked/);
      expect(tile("Предложено", /Ниша под роутер/)).toHaveTextContent("Согласуйте доп. работу");
      expect(screen.getByText("Ждут вашего решения: 2")).toBeInTheDocument();
      for (const b of screen.getAllByRole("region").flatMap((r) => within(r).queryAllByRole("button"))) {
        expect(b).toHaveAttribute("draggable", "false");
      }
      // The sums for a narrow screen; no plan buttons and no "Add task"
      const sums = screen.getByRole("banner").querySelector("dl")!;
      expect(sums).toHaveTextContent(/Работы.*Материалы.*Итого.*Оплачено/);
      expect(screen.queryByRole("button", { name: "Добавить задачу" })).toBeNull();
      await userEvent.click(boxes);
      expect(onOpen).toHaveBeenCalledWith("socket_boxes");
    });

    it("a dragged tile goes nowhere", () => {
      const sent = stubApi({});
      const onOpen = vi.fn();
      render(<WorkBoard state={workState({ can: CLIENT, assignees: [] })} run={live()} busy={false} open={null} onOpen={onOpen} />);
      drag(tile("На приёмке", /Сверление и установка подрозетников/), column("Принято"));
      expect(column("Принято")).not.toHaveAttribute("data-drop");
      fireEvent.drop(column("Принято"));
      expect(onOpen).not.toHaveBeenCalled();
      expect(sent).toHaveLength(0);
    });

    it("a plan with the client asks to approve it", async () => {
      const user = userEvent.setup();
      const sent = stubApi({ "POST /api/projects/p1/work/plan/approve": workState({ can: CLIENT }) });
      vi.stubGlobal("confirm", vi.fn(() => true));
      render(<WorkBoard state={draftState("proposed", CLIENT)} run={live()} busy={false} open={null} onOpen={vi.fn()} />);
      expect(screen.getByRole("heading", { level: 2, name: "Утвердите план" })).toBeInTheDocument();
      expect(screen.queryByText("План у заказчика, ждём утверждения.")).toBeNull();
      expect(screen.getAllByRole("button", { name: /Утвердить план|Отправить заказчику|Отозвать/ })).toHaveLength(1);
      await user.click(screen.getByRole("button", { name: "Утвердить план" }));
      expect(confirm).toHaveBeenCalledWith(expect.stringMatching(/^Утвердить план работ на /));
      expect(sent[0].method).toBe("POST");
      expect(sent[0].body).toBeUndefined();
    });
  });
});
