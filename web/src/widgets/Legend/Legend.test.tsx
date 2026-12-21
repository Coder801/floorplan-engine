import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { item } from "@/shared/testData";
import { Legend } from "./index";

const entries = [
  { key: "socket", text: "Розетка", items: [item("E-SOCKET"), item("E-TEXT", { k: "f", d: "M0 0L5 5L0 5Z" })] },
  { key: "board", text: "Щит", items: [item("E-BOARD")] },
];

describe("Legend", () => {
  it("lists what the symbols mean and folds, remembering it", async () => {
    localStorage.setItem("legend", "open");
    render(<Legend entries={entries} />);
    const head = screen.getByRole("button", { name: /Условные обозначения/ });
    expect(head).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Розетка")).toBeInTheDocument();
    await userEvent.click(head);
    expect(screen.queryByText("Розетка")).toBeNull();
    expect(localStorage.getItem("legend")).toBe("closed");
  });

  it("is closed until the user opens it, and Escape closes it", async () => {
    localStorage.removeItem("legend");
    const { unmount } = render(<Legend entries={entries} />);
    const head = screen.getByRole("button", { name: /Условные обозначения/ });
    expect(head).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Розетка")).toBeNull();
    await userEvent.click(head);
    expect(localStorage.getItem("legend")).toBe("open");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByText("Розетка")).toBeNull();
    expect(localStorage.getItem("legend")).toBe("closed");
    unmount();
    localStorage.removeItem("legend");
  });

  it("the title follows the project language; nothing without entries", () => {
    const { container, rerender } = render(<Legend entries={entries} language="en" />);
    expect(screen.getByRole("group", { name: "Legend" })).toBeInTheDocument();
    rerender(<Legend entries={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("Legend box", () => {
  it("reports only where its button ends: opening does not move the drawing; null when gone", async () => {
    const boxes: unknown[] = [];
    const { rerender } = render(<Legend entries={entries} onBox={(b) => boxes.push(b)} />);
    expect(boxes).toEqual([{ right: 0, bottom: 0 }]);  // jsdom lays nothing out
    await userEvent.click(screen.getByRole("button"));
    expect(boxes).toHaveLength(1);
    rerender(<Legend entries={[]} onBox={(b) => boxes.push(b)} />);
    expect(boxes.at(-1)).toBeNull();
  });
});
