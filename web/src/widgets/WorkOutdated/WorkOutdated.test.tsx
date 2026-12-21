import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { stubApi } from "@/shared/testApi";
import type { WorkRun } from "@/shared/work";
import { CLIENT, draftState, INSTALLER, workState } from "@/widgets/WorkStage/mock";
import { WorkOutdated } from "./index";

const live = (): WorkRun => vi.fn(async (call) => { await call("p1"); return true; });
const TEXT = "План из старой сборки: в чертеже и объёмах работ есть изменения.";

describe("WorkOutdated", () => {
  it("is shown only to the studio and only for an outdated plan", () => {
    const { rerender } = render(<WorkOutdated state={draftState("draft", undefined, true)} run={live()} busy={false} />);
    expect(screen.getByText(TEXT)).toBeInTheDocument();
    rerender(<WorkOutdated state={draftState("draft")} run={live()} busy={false} />);
    expect(screen.queryByText(TEXT)).toBeNull();
    rerender(<WorkOutdated state={draftState("proposed", CLIENT, true)} run={live()} busy={false} />);
    expect(screen.queryByText(TEXT)).toBeNull();
    rerender(<WorkOutdated state={draftState("proposed", INSTALLER, true)} run={live()} busy={false} />);
    expect(screen.queryByText(TEXT)).toBeNull();
  });

  it("asks in a dialog, then discards the plan and makes it again", async () => {
    const user = userEvent.setup();
    const sent = stubApi({
      "POST /api/projects/p1/work/plan/discard": workState({ plan: null, tasks: [] }),
      "POST /api/projects/p1/work/plan": draftState("draft"),
    });
    render(<WorkOutdated state={draftState("proposed", undefined, true)} run={live()} busy={false} />);
    await user.click(screen.getByRole("button", { name: "Пересоздать план" }));
    const dialog = screen.getByRole("alertdialog", { name: "Пересоздать план?" });
    expect(dialog).toHaveAccessibleDescription(/Правки плана пропадут/);
    await user.click(screen.getByRole("button", { name: "Отмена" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(sent).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Пересоздать план" }));
    await user.click(screen.getByRole("button", { name: "Пересоздать" }));
    expect(sent.map((r) => r.path)).toEqual(["/api/projects/p1/work/plan/discard", "/api/projects/p1/work/plan"]);
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });
});
