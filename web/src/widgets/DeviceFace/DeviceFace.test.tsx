import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { frameFace } from "./face";
import { DeviceFace } from "./index";

describe("frameFace", () => {
  it("a frame grows by the 71 mm pitch per post", () => {
    expect(frameFace([{ type: "socket", own: true }])).toEqual({ width: 86, height: 86, centers: [43] });
    const three = frameFace(Array.from({ length: 3 }, () => ({ type: "socket", own: true })));
    expect(three.width).toBe(228);
    expect(three.centers).toEqual([43, 114, 185]);
  });
});

describe("DeviceFace", () => {
  it("draws every post of the frame with its sizes, the other points dimmed", () => {
    const { container } = render(<DeviceFace block={{ posts: 3, x: 400, y: 300, wall: "w1", items: [
      { type: "socket", posts: 2, own: true }, { type: "tv", posts: 1, own: false },
    ] }} />);
    expect(screen.getByRole("img", { name: "Рамка на стене: постов 3, 228 × 86 мм, 400 мм от начала стены, 300 мм от пола" })).toBeInTheDocument();
    expect(screen.getByText("71")).toBeInTheDocument();  // the pitch over the first two posts
    expect(screen.getByText("TV")).toBeInTheDocument();
    expect(screen.getByText("400 мм")).toBeInTheDocument();  // from the wall start
    expect(screen.queryByText("2600 мм")).toBeNull();  // no wall length in the build: no right side
    expect(screen.getByText("300 мм")).toBeInTheDocument();  // from the floor
    expect(container.querySelectorAll("g")).toHaveLength(3);
    expect(container.querySelectorAll("g[class*=other]")).toHaveLength(1);
  });

  it("a two-key switch has its key split; a lone post has no pitch", () => {
    const keyPaths = (keys?: number) => {
      const { container, unmount } = render(<DeviceFace block={{ posts: 1, x: 0, y: 900, wall: "w1", items: [{ type: "switch", posts: 1, own: true, keys }] }} />);
      const n = container.querySelectorAll("g path").length;
      expect(screen.queryByText("71")).toBeNull();
      unmount();
      return n;
    };
    expect(keyPaths(2)).toBe(keyPaths(undefined) + 1);
  });

  it("a build without items draws the posts of the point as sockets", () => {
    const { container } = render(<DeviceFace block={{ posts: 2, x: 0, y: 300, wall: "w1" }} />);
    expect(container.querySelectorAll("g")).toHaveLength(2);
  });

  it("both sides of the wall: from its start and to its end", () => {
    render(<DeviceFace block={{ posts: 1, x: 400, y: 300, wall: "w1", length: 3000, items: [{ type: "socket", posts: 1, own: true }] }} />);
    expect(screen.getByText("400 мм")).toBeInTheDocument();
    expect(screen.getByText("2600 мм")).toBeInTheDocument();
  });
});
