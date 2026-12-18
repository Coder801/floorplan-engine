import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PointBlock } from "./index";

describe("PointBlock", () => {
  it("draws the frame with its posts and says where it stands", () => {
    const { container } = render(<PointBlock block={{ posts: 3, x: 400, y: 300, wall: "w1", items: [
      { type: "socket", posts: 1, own: true }, { type: "pass_switch", posts: 1, own: false }, { type: "tv", posts: 1, own: false },
    ] }} />);
    expect(screen.getByRole("img", { name: "Блок: постов 3, 400 мм от начала стены, 300 мм от пола" })).toBeInTheDocument();
    expect(screen.getByText("TV")).toBeInTheDocument();
    expect(screen.getByText("400 мм")).toBeInTheDocument();
    expect(container.querySelectorAll("circle")).toHaveLength(1);
  });

  it("an intermediate switch is told from a pass switch: a cross in the key, not a split", () => {
    const glyph = (type: string) => {
      const { container, unmount } = render(<PointBlock block={{ posts: 1, x: 0, y: 0, wall: "w1", items: [{ type, posts: 1, own: true }] }} />);
      const d = [...container.querySelectorAll("path")].map((p) => p.getAttribute("d")).filter((v) => !v?.startsWith("M8 ") && !v?.includes("H")).join("|");
      const keys = container.querySelectorAll("rect").length;
      unmount();
      return { d, keys };
    };
    const pass = glyph("pass_switch"), cross = glyph("cross_switch");
    expect(cross.keys).toBe(pass.keys);
    expect(pass.d).toMatch(/V/);
    expect(cross.d).toMatch(/L.*M.*L/);
    expect(cross.d).not.toBe(pass.d);
  });
});
