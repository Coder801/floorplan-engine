import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BoxPlace } from "./index";
import { place } from "./mock";

describe("BoxPlace", () => {
  it("на потолке: помещение и привязка от стен, как у рядов креплений", () => {
    render(<BoxPlace place={place()} label="К1" />);
    expect(screen.getByRole("region", { name: /^Коробка К1 в помещении/ })).toBeInTheDocument();
    expect(screen.getByText("На потолке · Кухня")).toBeInTheDocument();
    expect(screen.getByText("X 3750 мм от стены 1.A · Y 1350 мм от стены 1.D")).toBeInTheDocument();
  });

  it("на стене — марка стены; нет стены слева — от края помещения", () => {
    render(<BoxPlace place={place({ surface: "wall", wall: "1.B", x_from: null })} label="К2" />);
    expect(screen.getByText("На стене 1.B · Кухня")).toBeInTheDocument();
    expect(screen.getByText("X 3750 мм от края помещения · Y 1350 мм от стены 1.D")).toBeInTheDocument();
  });
});
