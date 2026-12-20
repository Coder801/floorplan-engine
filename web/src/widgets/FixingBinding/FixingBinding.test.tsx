import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { FixingBinding } from "./index";
import { drop, spot } from "./mock";

describe("FixingBinding", () => {
  it("место: где стрелять и как разложены кабели, без кнопки стены", () => {
    render(<FixingBinding fixing={spot()} onWall={vi.fn()} />);
    expect(screen.getByRole("region", { name: "Как крепить" })).toBeInTheDocument();
    expect(screen.getByText("Потолок: X 800 мм от стены 1.A · Y 1450 мм от стены 1.B")).toBeInTheDocument();
    expect(screen.getByText("Площадок: 2, кабелей на них: 3 + 2")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("спуск по стене открывает развёртку своей стены", async () => {
    const onWall = vi.fn();
    render(<FixingBinding fixing={drop()} onWall={onWall} />);
    expect(screen.getByText("Высоты от пола: 2700, 2200, 1700 мм")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Развёртка стены 1.C" }));
    expect(onWall).toHaveBeenCalledWith("elevation:kitchen.w3");
  });

  it("без перехода к стенам — без кнопки", () => {
    render(<FixingBinding fixing={drop()} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});
