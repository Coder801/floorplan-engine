import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ProgressBar } from "./index";

describe("ProgressBar", () => {
  it("names itself and says the percent done", () => {
    render(<ProgressBar value={0.426} label="Загрузка" />);
    const bar = screen.getByRole("progressbar", { name: "Загрузка" });
    expect(bar).toHaveAttribute("aria-valuenow", "43");
  });

  it("keeps the value inside 0…100", () => {
    render(<ProgressBar value={1.7} label="Загрузка" />);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
  });

  it("has no value while the end is not known", () => {
    render(<ProgressBar value={null} label="Загрузка" />);
    expect(screen.getByRole("progressbar")).not.toHaveAttribute("aria-valuenow");
  });
});
