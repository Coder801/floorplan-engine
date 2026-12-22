import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DownloadMenu, FILES_PAUSED } from "./index";

describe("DownloadMenu", () => {
  it.runIf(FILES_PAUSED)("sheet PNG and DXF are paused: shown off, with a note", async () => {
    const user = userEvent.setup();
    const onPng = vi.fn();
    render(<DownloadMenu onPng={onPng} dxf={{ href: "/api/projects/p1/out/project.dxf", name: "project.dxf" }} />);
    await user.click(screen.getByRole("button", { name: "Скачать" }));
    const png = screen.getByRole("menuitem", { name: /Лист для альбома/ });
    const dxf = screen.getByRole("menuitem", { name: /Проект для AutoCAD/ });
    expect(png).toBeDisabled();
    expect(dxf).toBeDisabled();
    expect(dxf).not.toHaveAttribute("download");
    expect(png).toHaveTextContent("Временно недоступно");
    await user.click(png);
    expect(onPng).not.toHaveBeenCalled();
  });

  it.skipIf(FILES_PAUSED)("offers the sheet PNG and the project DXF", async () => {
    const user = userEvent.setup();
    const onPng = vi.fn();
    render(<DownloadMenu onPng={onPng} dxf={{ href: "/api/projects/p1/out/project.dxf", name: "project.dxf" }} />);
    const button = screen.getByRole("button", { name: "Скачать" });
    expect(button).toHaveAttribute("aria-expanded", "false");
    await user.click(button);
    expect(screen.getByRole("menuitem", { name: /Проект для AutoCAD/ })).toHaveAttribute("download", "project.dxf");
    await user.click(screen.getByRole("menuitem", { name: /Лист для альбома/ }));
    expect(onPng).toHaveBeenCalledOnce();
  });

  it.skipIf(FILES_PAUSED)("without a sheet or a build the items are off", async () => {
    const user = userEvent.setup();
    render(<DownloadMenu onPng={null} dxf={null} />);
    await user.click(screen.getByRole("button", { name: "Скачать" }));
    expect(screen.getByRole("menuitem", { name: /Лист для альбома/ })).toBeDisabled();
    expect(screen.getByRole("menuitem", { name: /Проект не собран/ })).toBeDisabled();
  });

  it("the estimate for print opens its dialog; off without a build, gone without electrical", async () => {
    const user = userEvent.setup();
    const { rerender } = render(<DownloadMenu onPng={null} dxf={null} report="p1" />);
    await user.click(screen.getByRole("button", { name: "Скачать" }));
    await user.click(screen.getByRole("menuitem", { name: /Смета для печати/ }));
    expect(screen.getByRole("dialog", { name: "Смета для печати" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Отмена" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    rerender(<DownloadMenu onPng={null} dxf={null} report={null} />);
    await user.click(screen.getByRole("button", { name: "Скачать" }));
    expect(screen.getByRole("menuitem", { name: /Смета для печати/ })).toBeDisabled();
    rerender(<DownloadMenu onPng={null} dxf={null} />);
    expect(screen.queryByRole("menuitem", { name: /Смета для печати/ })).toBeNull();
  });

  it("DXF per room: a ZIP link when the build has rooms.zip, no item without it", async () => {
    const user = userEvent.setup();
    const rooms = { href: "/api/projects/p1/out/rooms.zip", name: "p1-rooms.zip" };
    const { rerender } = render(<DownloadMenu onPng={null} dxf={null} rooms={rooms} />);
    await user.click(screen.getByRole("button", { name: "Скачать" }));
    const item = screen.getByRole("menuitem", { name: /DXF по комнатам/ });
    expect(item).toHaveAttribute("href", rooms.href);
    expect(item).toHaveAttribute("download", "p1-rooms.zip");
    expect(item).toHaveTextContent("план, потолок и стены");
    rerender(<DownloadMenu onPng={null} dxf={null} rooms={null} />);
    expect(screen.queryByRole("menuitem", { name: /DXF по комнатам/ })).toBeNull();
  });
});
