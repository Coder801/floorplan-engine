import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { resetSelection, view } from "@/shared/store";
import { PassScheme } from "./index";
import { COLORS, doorPass, lowPass } from "./mock";

beforeEach(() => resetSelection());

describe("PassScheme", () => {
  it("the sleeves face-on with their numbers, the cables in group colours, the cut with sizes", () => {
    const { container } = render(<PassScheme sleeves={doorPass()} colors={COLORS} />);
    expect(screen.getByRole("group", { name: "Гильзы проходки: 2" })).toBeInTheDocument();
    expect(screen.getByText("1 · Ø40")).toBeInTheDocument();
    expect(screen.getByText("2 · Ø25")).toBeInTheDocument();
    const cables = container.querySelectorAll("ul rect");
    expect(cables).toHaveLength(8);
    expect(cables[0]).toHaveStyle({ fill: COLORS.QF1 });
    expect(screen.getByRole("img", { name: "Разрез: стена 120 мм, гильза 140 мм" })).toBeInTheDocument();
    expect(screen.getByText("стена 120 мм")).toBeInTheDocument();
    expect(screen.getByText("гильза 140 мм")).toBeInTheDocument();
  });

  it("an assumed wall says so; no wall thickness — no cut", () => {
    const { unmount } = render(<PassScheme sleeves={doorPass({ wall_assumed: true })} />);
    expect(screen.getByText("стена 120 мм (допущение)")).toBeInTheDocument();
    unmount();
    const { container } = render(<PassScheme sleeves={lowPass()} />);
    expect(screen.queryByRole("img")).toBeNull();
    expect(container.querySelectorAll("ul circle")).toHaveLength(4);  // pipe, foam, two cables
  });

  it("a cable under the cursor lights its line", async () => {
    const { container, unmount } = render(<PassScheme sleeves={doorPass()} colors={COLORS} />);
    const user = userEvent.setup();
    await user.hover(container.querySelectorAll("ul rect")[1]);
    expect(view.get().lit).toEqual(new Set(["wire:wire_2"]));
    unmount();
    expect(view.get().lit).toBeNull();
  });
});
